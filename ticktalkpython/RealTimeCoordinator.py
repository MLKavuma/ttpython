# Copyright 2021 Carnegie Mellon University
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to
# deal in the Software without restriction, including without limitation the
# rights to use, copy, modify, merge, publish, distribute, sublicense, and/or
# sell copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in
# all copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING
# FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER
# DEALINGS IN THE SOFTWARE.

'''
RealTimeCoordinator - Specialized placement for deadline-sensitive applications.

Optimizes for minimal makespan by placing critical-path tasks on fastest
devices and co-locating dependent tasks to reduce communication delays.
'''

from typing import Dict, Set, List, Tuple
from collections import defaultdict, deque
from . import DebugLogger

logger = DebugLogger.get_logger('RealTimeCoordinator')


class RealTimeCoordinator:
    """
    Coordinator optimized for real-time (deadline-sensitive) applications.
    
    Strategy: Minimize execution time (makespan) to meet deadlines
    - Identify critical path (longest dependency chain)
    - Place critical-path SQs on fastest/most capable devices
    - Co-locate dependent SQs to eliminate communication overhead
    - Use premium resources for time-critical tasks
    """
    
    def __init__(self):
        logger.info("RealTimeCoordinator initialized")
    
    def place(self, unified_graph, app_id: str, occupied_devices: Set[str] = None) -> Dict[str, str]:
        """
        Place application optimized for real-time deadline satisfaction.
        
        :param unified_graph: UnifiedPlacementGraph with all possibilities
        :param app_id: Application identifier to place
        :param occupied_devices: Optional set of devices already occupied by higher-priority apps
        :return: Mapping {sq_name: device_name} for this application
        """
        logger.info(f"Placing application '{app_id}' with real-time optimization")
        
        occupied_devices = occupied_devices or set()
        app_data = unified_graph.applications[app_id]
        graph = app_data['graph']
        
        # Get nodes and edges for this application
        app_nodes = unified_graph.get_nodes_for_app(app_id)
        app_edges = unified_graph.get_edges_for_app(app_id)
        
        # Build dependency structure
        dependencies = self._build_dependency_map(app_edges)
        reverse_deps = self._build_reverse_dependency_map(app_edges)
        
        # Compute critical path
        critical_path = self._compute_critical_path(graph.sqs, dependencies, reverse_deps)
        logger.info(f"Critical path length: {len(critical_path)} SQs")
        logger.debug(f"Critical path: {[sq.sq_name for sq in critical_path]}")
        
        # Get available devices (prefer unoccupied for premium placement)
        available_devices = self._get_prioritized_devices(unified_graph, occupied_devices)
        logger.debug(f"Available devices (priority order): {available_devices}")
        
        # Create mapping
        mapping = {}
        placed_sqs = set()
        
        # Phase 1: Place critical path SQs on best devices with co-location
        self._place_critical_path(critical_path, app_nodes, available_devices, mapping, placed_sqs)
        
        # Phase 2: Place remaining SQs
        remaining_sqs = [sq for sq in graph.sqs if sq.sq_name not in placed_sqs]
        for sq in remaining_sqs:
            device = self._place_single_sq(sq, app_nodes, available_devices)
            mapping[sq.sq_name] = device
            placed_sqs.add(sq.sq_name)
        
        logger.info(f"Placement complete: {len(mapping)} SQs mapped")
        return mapping
    
    def _build_dependency_map(self, edges: List[Tuple]) -> Dict:
        """Build forward dependency map (SQ -> list of dependent SQs)."""
        dependencies = defaultdict(list)
        for src_node, dst_node, symbol in edges:
            dependencies[src_node.sq.sq_name].append(dst_node.sq)
        return dependencies
    
    def _build_reverse_dependency_map(self, edges: List[Tuple]) -> Dict:
        """Build reverse dependency map (SQ -> list of predecessor SQs)."""
        reverse_deps = defaultdict(list)
        for src_node, dst_node, symbol in edges:
            reverse_deps[dst_node.sq.sq_name].append(src_node.sq)
        return reverse_deps
    
    def _compute_critical_path(self, sqs: List, dependencies: Dict, reverse_deps: Dict) -> List:
        """
        Compute critical path (longest dependency chain) using topological sort + longest path.
        
        Returns list of SQ objects on critical path, ordered from start to end.
        """
        # Build SQ name to object map
        sq_map = {sq.sq_name: sq for sq in sqs}
        
        # Compute longest path to each SQ using dynamic programming
        longest_path_length = {}
        predecessor_in_path = {}
        
        # Topological sort using Kahn's algorithm
        in_degree = {sq.sq_name: len(reverse_deps.get(sq.sq_name, [])) for sq in sqs}
        queue = deque([sq.sq_name for sq in sqs if in_degree[sq.sq_name] == 0])
        
        # Initialize source nodes
        for sq_name in queue:
            longest_path_length[sq_name] = 1
            predecessor_in_path[sq_name] = None
        
        # Process nodes in topological order
        while queue:
            current = queue.popleft()
            current_length = longest_path_length.get(current, 1)
            
            # Update successors
            for successor_sq in dependencies.get(current, []):
                successor_name = successor_sq.sq_name
                
                # Check if this path is longer
                new_length = current_length + 1
                if new_length > longest_path_length.get(successor_name, 0):
                    longest_path_length[successor_name] = new_length
                    predecessor_in_path[successor_name] = current
                
                # Decrease in-degree and add to queue if ready
                in_degree[successor_name] -= 1
                if in_degree[successor_name] == 0:
                    queue.append(successor_name)
        
        # Find the end of critical path (node with longest path)
        if not longest_path_length:
            # Graph has no dependencies, return arbitrary SQ
            return [sqs[0]] if sqs else []
        
        end_node = max(longest_path_length, key=longest_path_length.get)
        
        # Reconstruct critical path by following predecessors
        critical_path = []
        current = end_node
        while current is not None:
            critical_path.append(sq_map[current])
            current = predecessor_in_path.get(current)
        
        # Reverse to get path from start to end
        critical_path.reverse()
        
        return critical_path
    
    def _get_prioritized_devices(self, unified_graph, occupied_devices: Set[str]) -> List[str]:
        """
        Get devices prioritized for real-time placement.
        
        For real-time apps, unoccupied devices are strongly preferred.
        """
        all_devices = list(unified_graph.ensembles.keys())
        
        # Strongly prefer unoccupied devices
        unoccupied = [d for d in all_devices if d not in occupied_devices]
        occupied = [d for d in all_devices if d in occupied_devices]
        
        return unoccupied + occupied
    
    def _place_critical_path(self, critical_path: List, nodes: List,
                            available_devices: List[str], mapping: Dict, placed_sqs: Set):
        """
        Place critical path SQs with co-location preference.
        
        Try to place entire critical path on single device for minimal latency.
        """
        if not critical_path:
            return
        
        logger.debug("Attempting to co-locate critical path...")
        
        # Try to find a device that can host entire critical path
        for device in available_devices:
            can_place_all = True
            for sq in critical_path:
                compatible_nodes = [n for n in nodes 
                                   if n.sq.sq_name == sq.sq_name and n.device == device]
                if not compatible_nodes:
                    can_place_all = False
                    break
            
            if can_place_all:
                # Place entire critical path on this device
                for sq in critical_path:
                    mapping[sq.sq_name] = device
                    placed_sqs.add(sq.sq_name)
                logger.info(f"Co-located entire critical path on {device}")
                return
        
        # If co-location not possible, place on best available devices sequentially
        logger.debug("Co-location not possible, placing critical path sequentially on best devices")
        for sq in critical_path:
            device = self._find_best_device_for_sq(sq, nodes, available_devices)
            mapping[sq.sq_name] = device
            placed_sqs.add(sq.sq_name)
            logger.debug(f"Placed critical SQ {sq.sq_name} on {device}")
    
    def _place_single_sq(self, sq, nodes: List, available_devices: List[str]) -> str:
        """Place a single non-critical SQ."""
        return self._find_best_device_for_sq(sq, nodes, available_devices)
    
    def _find_best_device_for_sq(self, sq, nodes: List, available_devices: List[str]) -> str:
        """Find best available device for an SQ (prefers unoccupied devices)."""
        sq_nodes = [n for n in nodes if n.sq.sq_name == sq.sq_name]
        
        # Prefer available devices
        available_nodes = [n for n in sq_nodes if n.device in available_devices]
        
        if available_nodes:
            # Use first available device (prioritized order)
            return available_nodes[0].device
        
        # Fallback: use any compatible device
        if sq_nodes:
            return sq_nodes[0].device
        
        # Last resort
        return available_devices[0] if available_devices else "default_device"
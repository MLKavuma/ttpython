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
StreamingCoordinator - Specialized placement for streaming applications.

Optimizes for throughput and pipeline efficiency by co-locating streaming
SQs to minimize communication overhead.
'''

from typing import Dict, Set, List, Tuple
from collections import defaultdict
from . import DebugLogger

logger = DebugLogger.get_logger('StreamingCoordinator')


class StreamingCoordinator:
    """
    Coordinator optimized for streaming applications.
    
    Strategy: Maximize throughput by minimizing communication overhead
    - Co-locate streaming pipelines on same device when possible
    - Keep producer-consumer pairs together
    - Minimize inter-device data transfer for streaming paths
    """
    
    def __init__(self):
        logger.info("StreamingCoordinator initialized")
    
    def place(self, unified_graph, app_id: str, occupied_devices: Set[str] = None) -> Dict[str, str]:
        """
        Place application optimized for streaming throughput.
        
        :param unified_graph: UnifiedPlacementGraph with all possibilities
        :param app_id: Application identifier to place
        :param occupied_devices: Optional set of devices already occupied by higher-priority apps
        :return: Mapping {sq_name: device_name} for this application
        """
        logger.info(f"Placing application '{app_id}' with streaming optimization")
        
        occupied_devices = occupied_devices or set()
        app_data = unified_graph.applications[app_id]
        graph = app_data['graph']
        
        # Get nodes and edges for this application
        app_nodes = unified_graph.get_nodes_for_app(app_id)
        app_edges = unified_graph.get_edges_for_app(app_id)
        
        # Identify streaming SQs
        streaming_sqs = [sq for sq in graph.sqs if sq.is_streaming]
        logger.debug(f"Found {len(streaming_sqs)} streaming SQs out of {len(graph.sqs)} total")
        
        # Build dependency map for pipeline identification
        dependencies = self._build_dependency_map(app_edges)
        
        # Identify streaming pipelines (chains of streaming SQs)
        pipelines = self._identify_pipelines(streaming_sqs, dependencies)
        logger.debug(f"Identified {len(pipelines)} streaming pipelines")
        
        # Get available devices (excluding occupied)
        available_devices = self._get_available_devices(unified_graph, occupied_devices)
        logger.debug(f"Available devices: {available_devices}")
        
        # Create mapping
        mapping = {}
        
        # Place pipelines first (most critical for streaming performance)
        for pipeline in pipelines:
            self._place_pipeline(pipeline, app_nodes, available_devices, mapping)
        
        # Place remaining SQs (non-streaming or not in pipelines)
        remaining_sqs = [sq for sq in graph.sqs if sq.sq_name not in mapping]
        for sq in remaining_sqs:
            device = self._place_single_sq(sq, app_nodes, available_devices)
            mapping[sq.sq_name] = device
        
        logger.info(f"Placement complete: {len(mapping)} SQs mapped")
        return mapping
    
    def _build_dependency_map(self, edges: List[Tuple]) -> Dict:
        """Build dependency map from edges."""
        dependencies = defaultdict(list)
        for src_node, dst_node, symbol in edges:
            dependencies[src_node.sq.sq_name].append(dst_node.sq.sq_name)
        return dependencies
    
    def _identify_pipelines(self, streaming_sqs: List, dependencies: Dict) -> List[List[str]]:
        """
        Identify streaming pipelines (chains of dependent streaming SQs).
        
        Returns list of pipelines, where each pipeline is a list of SQ names in order.
        """
        pipelines = []
        streaming_sq_names = {sq.sq_name for sq in streaming_sqs}
        visited = set()
        
        # Find pipeline starting points (streaming SQs with no streaming predecessors)
        for sq in streaming_sqs:
            if sq.sq_name in visited:
                continue
            
            # Build pipeline by following streaming dependencies
            pipeline = [sq.sq_name]
            visited.add(sq.sq_name)
            
            # Follow chain forward
            current = sq.sq_name
            while current in dependencies:
                # Find next streaming SQ in chain
                next_sqs = [dest for dest in dependencies[current] 
                           if dest in streaming_sq_names and dest not in visited]
                if not next_sqs:
                    break
                # Take first streaming successor
                next_sq = next_sqs[0]
                pipeline.append(next_sq)
                visited.add(next_sq)
                current = next_sq
            
            if len(pipeline) > 0:
                pipelines.append(pipeline)
        
        # Sort by pipeline length (longest first - most critical)
        pipelines.sort(key=len, reverse=True)
        return pipelines
    
    def _get_available_devices(self, unified_graph, occupied_devices: Set[str]) -> List[str]:
        """Get list of available devices (not occupied)."""
        all_devices = set(unified_graph.ensembles.keys())
        available = all_devices - occupied_devices
        return list(available)
    
    def _place_pipeline(self, pipeline: List[str], nodes: List, 
                       available_devices: List[str], mapping: Dict):
        """
        Place an entire pipeline, preferring co-location on single device.
        """
        logger.debug(f"Placing pipeline: {pipeline}")
        
        # Try to find a device that can host the entire pipeline
        for device in available_devices:
            # Check if all SQs in pipeline have nodes on this device
            can_place_all = True
            for sq_name in pipeline:
                # Find nodes for this SQ on this device
                compatible_nodes = [n for n in nodes 
                                   if n.sq.sq_name == sq_name and n.device == device]
                if not compatible_nodes:
                    can_place_all = False
                    break
            
            if can_place_all:
                # Place entire pipeline on this device
                for sq_name in pipeline:
                    mapping[sq_name] = device
                logger.debug(f"  Co-located entire pipeline on {device}")
                return
        
        # If co-location not possible, place sequentially on available devices
        logger.debug(f"  Co-location not possible, distributing pipeline")
        for sq_name in pipeline:
            device = self._find_device_for_sq(sq_name, nodes, available_devices)
            mapping[sq_name] = device
    
    def _place_single_sq(self, sq, nodes: List, available_devices: List[str]) -> str:
        """Place a single SQ on an available device."""
        device = self._find_device_for_sq(sq.sq_name, nodes, available_devices)
        logger.debug(f"Placed {sq.sq_name} on {device}")
        return device
    
    def _find_device_for_sq(self, sq_name: str, nodes: List, available_devices: List[str]) -> str:
        """Find a compatible available device for an SQ."""
        # Find all nodes for this SQ
        sq_nodes = [n for n in nodes if n.sq.sq_name == sq_name]
        
        # Filter to available devices
        available_nodes = [n for n in sq_nodes if n.device in available_devices]
        
        if not available_nodes:
            # Fallback: use any compatible device (even if occupied)
            logger.warning(f"No available devices for {sq_name}, using any compatible device")
            if sq_nodes:
                return sq_nodes[0].device
            else:
                # Last resort: use first available device
                return available_devices[0] if available_devices else list(nodes)[0].device
        
        # Return first available compatible device
        return available_nodes[0].device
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

"""
Coordinator - Multi-application placement coordination algorithms.

Coordinators solve the multi-app placement problem by selecting which
PlacementNodes to activate while respecting:
- Resource conflicts (no device oversubscription)
- Application priorities
- Performance objectives (makespan, energy)

Coordination strategy:
- GreedyPriority: Sequential placement by priority
"""

from typing import Dict, List, Tuple
from abc import ABC, abstractmethod
import random
from collections import defaultdict

from .ConflictGraph import ConflictGraph
from .ObjectiveCalculator import ObjectiveCalculator
from . import DebugLogger

logger = DebugLogger.get_logger('Coordinator')


class Coordinator(ABC):
    """
    Base class for multi-application coordination algorithms.
    
    Coordinators take a UnifiedPlacementGraph and select which PlacementNodes
    to activate, producing a valid multi-app mapping.
    """
    
    def __init__(self, unified_graph, conflict_graph=None):
        """
        Initialize coordinator.
        
        :param unified_graph: UnifiedPlacementGraph with all apps
        :param conflict_graph: Optional pre-built ConflictGraph
        """
        self.unified_graph = unified_graph
        self.conflict_graph = conflict_graph or ConflictGraph(unified_graph)
        self.calc = ObjectiveCalculator()
    
    @abstractmethod
    def coordinate(self) -> Dict[str, Dict[str, str]]:
        """
        Perform multi-app coordination.
        
        :return: Dict mapping app_id -> {sq_name -> device_name}
        """
        pass
    
    def _nodes_to_mapping(self, selected_nodes: List) -> Dict[str, Dict[str, str]]:
        """
        Convert selected PlacementNodes to multi-app mapping format.
        
        :param selected_nodes: List of selected PlacementNodes
        :return: {app_id: {sq_name: device_name}}
        """
        mappings = defaultdict(dict)
        for node in selected_nodes:
            mappings[node.app_id][node.sq.sq_name] = node.device
        return dict(mappings)
    
    def _is_valid_selection(self, selected_nodes: List) -> bool:
        """
        Check if selection is valid (no conflicts, complete).
        
        :param selected_nodes: List of PlacementNodes
        :return: True if valid
        """
        # Check conflicts
        if not self.conflict_graph.is_valid_selection(selected_nodes):
            return False
        
        # Check completeness (all SQs mapped)
        mapped_sqs = {(node.app_id, node.sq.sq_name) for node in selected_nodes}
        required_sqs = {
            (app_id, sq.sq_name)
            for app_id, app_data in self.unified_graph.applications.items()
            for sq in app_data['graph'].sqs
        }
        
        return mapped_sqs == required_sqs


class GreedyPriorityCoordinator(Coordinator):
    """
    Greedy priority-based coordination.
    
    Strategy:
    1. Sort applications by priority (high to low)
    2. For each app, assign optimal placement ignoring lower-priority apps
    3. Mark used devices as unavailable for subsequent apps
    
    Result: High-priority apps get optimal placement, low-priority get leftovers.
    """
    
    def coordinate(self) -> Dict[str, Dict[str, str]]:
        """
        Perform greedy priority-based coordination.
        
        :return: Multi-app mapping
        """
        logger.info("Starting GreedyPriority coordination...")
        
        # Sort apps by priority (lower number = higher priority)
        sorted_apps = sorted(
            self.unified_graph.applications.items(),
            key=lambda x: x[1]['priority']
        )
        
        selected_nodes = []
        used_devices = set()
        
        for app_id, app_data in sorted_apps:
            priority = app_data['priority']
            logger.info(f"Processing {app_id} (priority={priority})")
            
            # Get available nodes for this app (not using taken devices)
            available_nodes = [
                node for node in self.unified_graph.get_nodes_for_app(app_id)
                if node.device not in used_devices
            ]
            
            if not available_nodes:
                logger.error(f"No available nodes for {app_id}!")
                continue
            
            # Greedily select best placement for this app
            app_mapping = self._greedy_select_app(app_id, available_nodes)
            selected_nodes.extend(app_mapping)
            
            # Mark devices as used
            for node in app_mapping:
                used_devices.add(node.device)
            
            logger.info(f"  Placed {len(app_mapping)} SQs on {len(set(n.device for n in app_mapping))} devices")
        
        mappings = self._nodes_to_mapping(selected_nodes)
        logger.info(f"GreedyPriority complete: {len(mappings)} apps coordinated")
        return mappings
    
    def _greedy_select_app(self, app_id: str, available_nodes: List) -> List:
        """
        Select best placement for single app from available nodes.
        
        Uses random sampling to find good placement.
        
        :param app_id: Application identifier
        :param available_nodes: Available PlacementNodes for this app
        :return: List of selected PlacementNodes
        """
        # Group nodes by SQ
        sq_to_nodes = defaultdict(list)
        for node in available_nodes:
            sq_to_nodes[node.sq.sq_name].append(node)
        
        # DETERMINISTIC GREEDY: For each SQ, pick best available node
        selected = []
        for sq_name, nodes in sorted(sq_to_nodes.items()):
            if not nodes:
                logger.warning(f"No available nodes for {sq_name}!")
                continue
            # Pick node with LOWEST execution time (greedy choice)
            best_node = min(nodes, key=lambda n: n.execution_time or float('inf'))
            selected.append(best_node)
            logger.debug(f"  {sq_name} → {best_node.device} "f"(exec_time={best_node.execution_time:.6f}s)")

        return selected
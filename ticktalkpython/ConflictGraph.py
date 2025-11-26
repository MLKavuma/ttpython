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
ConflictGraph - Detects resource conflicts in multi-application placement.

In multi-app scenarios, multiple PlacementNodes may target the same device,
creating potential conflicts. The ConflictGraph identifies which nodes cannot
coexist in a valid deployment.

Key Concepts:
- Device Conflict: Multiple SQs assigned to same device (resource contention)
- Conflict Set: Group of nodes that share a device
- Valid Selection: No two nodes in selection share a device (unless explicitly allowed)
"""

from typing import Dict, List, Set, Tuple
from collections import defaultdict
from . import DebugLogger

logger = DebugLogger.get_logger('ConflictGraph')


class ConflictGraph:
    """
    Represents resource conflicts between placement options.
    
    Given a UnifiedPlacementGraph, identifies which PlacementNodes compete
    for the same devices. Used by coordinators to ensure valid multi-app
    placements without oversubscription.
    """
    
    def __init__(self, unified_graph):
        """
        Build conflict graph from unified placement graph.
        
        :param unified_graph: UnifiedPlacementGraph containing all apps
        """
        self.unified_graph = unified_graph
        
        # Map: device_name -> list of nodes targeting that device
        self.device_to_nodes: Dict[str, List] = defaultdict(list)
        
        # Map: node -> set of conflicting nodes
        self.conflicts: Dict = {}
        
        logger.info("Building conflict graph...")
        self._build_device_mapping()
        self._build_conflicts()
        logger.info(f"Conflict graph built: {len(self.conflicts)} nodes with conflicts")
    
    def _build_device_mapping(self):
        """
        Map each device to all PlacementNodes that could use it.
        
        Creates index: device_name -> [node1, node2, ...]
        """
        for node in self.unified_graph.nodes:
            self.device_to_nodes[node.device].append(node)
        
        logger.debug(f"Device mapping: {len(self.device_to_nodes)} devices")
        for device, nodes in self.device_to_nodes.items():
            logger.debug(f"  {device}: {len(nodes)} potential placements")
    
    def _build_conflicts(self):
        """
        Build conflict relationships between nodes.
        
        Two nodes conflict if:
        1. They target the same device
        2. They belong to different applications (intra-app can share for now)
        
        Creates map: node -> set of conflicting nodes
        """
        for device, nodes in self.device_to_nodes.items():
            if len(nodes) <= 1:
                continue  # No conflict with single node
            
            # For each pair of nodes on this device
            for i, node_a in enumerate(nodes):
                if node_a not in self.conflicts:
                    self.conflicts[node_a] = set()
                
                for node_b in nodes[i+1:]:
                    # Conflict if from different applications
                    if node_a.app_id != node_b.app_id:
                        self.conflicts[node_a].add(node_b)
                        
                        if node_b not in self.conflicts:
                            self.conflicts[node_b] = set()
                        self.conflicts[node_b].add(node_a)
    
    def get_conflicts(self, node) -> Set:
        """
        Get all nodes that conflict with the given node.
        
        :param node: PlacementNode to check
        :return: Set of conflicting PlacementNodes
        """
        return self.conflicts.get(node, set())
    
    def has_conflict(self, node_a, node_b) -> bool:
        """
        Check if two nodes conflict.
        
        :param node_a: First PlacementNode
        :param node_b: Second PlacementNode
        :return: True if nodes conflict
        """
        return node_b in self.conflicts.get(node_a, set())
    
    def is_valid_selection(self, selected_nodes: List) -> bool:
        """
        Check if a selection of nodes is conflict-free.
        
        A selection is valid if no two selected nodes conflict
        (i.e., no device oversubscription across apps).
        
        :param selected_nodes: List of PlacementNodes to check
        :return: True if selection is valid
        """
        for i, node_a in enumerate(selected_nodes):
            for node_b in selected_nodes[i+1:]:
                if self.has_conflict(node_a, node_b):
                    logger.warning(
                        f"Conflict detected: {node_a.sq_id}@{node_a.device} "
                        f"vs {node_b.sq_id}@{node_b.device}"
                    )
                    return False
        return True
    
    def get_device_load(self, selected_nodes: List) -> Dict[str, List]:
        """
        Calculate device load from selected nodes.
        
        Returns which SQs are assigned to each device.
        
        :param selected_nodes: List of selected PlacementNodes
        :return: Dict mapping device_name -> list of SQ names
        """
        device_load = defaultdict(list)
        for node in selected_nodes:
            device_load[node.device].append(node.sq_id)
        return dict(device_load)
    
    def summary(self) -> str:
        """
        Generate summary of conflict graph.
        
        :return: Human-readable summary string
        """
        total_conflicts = sum(len(conflicts) for conflicts in self.conflicts.values())
        
        summary_lines = [
            "=== Conflict Graph Summary ===",
            f"Total nodes: {len(self.unified_graph.nodes)}",
            f"Devices: {len(self.device_to_nodes)}",
            f"Nodes with conflicts: {len(self.conflicts)}",
            f"Total conflict edges: {total_conflicts // 2}",  # Divide by 2 (bidirectional)
            ""
        ]
        
        # Show conflict hotspots (devices with most contention)
        device_contention = {
            device: len(nodes) 
            for device, nodes in self.device_to_nodes.items()
            if len(nodes) > 1
        }
        
        if device_contention:
            summary_lines.append("Contention hotspots:")
            for device, count in sorted(device_contention.items(), 
                                       key=lambda x: x[1], reverse=True):
                summary_lines.append(f"  {device}: {count} competing placements")
        
        return "\n".join(summary_lines)
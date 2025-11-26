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
BestEffortCoordinator - Specialized placement for non-critical applications.

Optimizes for resource efficiency by using leftover/idle resources and
avoiding premium devices reserved for critical applications.
'''

from typing import Dict, Set, List
from collections import Counter
from . import DebugLogger

logger = DebugLogger.get_logger('BestEffortCoordinator')


class BestEffortCoordinator:
    """
    Coordinator optimized for best-effort (non-critical) applications.
    
    Strategy: Minimize resource usage and interference with critical apps
    - Use idle/underutilized devices
    - Avoid premium/fast devices
    - Spread load across available devices
    - Accept higher communication costs for lower resource usage
    """
    
    def __init__(self):
        logger.info("BestEffortCoordinator initialized")
    
    def place(self, unified_graph, app_id: str, occupied_devices: Set[str] = None) -> Dict[str, str]:
        """
        Place application optimized for resource efficiency.
        
        :param unified_graph: UnifiedPlacementGraph with all possibilities
        :param app_id: Application identifier to place
        :param occupied_devices: Optional set of devices already occupied by higher-priority apps
        :return: Mapping {sq_name: device_name} for this application
        """
        logger.info(f"Placing application '{app_id}' with best-effort optimization")
        
        occupied_devices = occupied_devices or set()
        app_data = unified_graph.applications[app_id]
        graph = app_data['graph']
        
        # Get nodes for this application
        app_nodes = unified_graph.get_nodes_for_app(app_id)
        
        # Get available devices, prioritizing unoccupied ones
        available_devices = self._get_prioritized_devices(unified_graph, occupied_devices)
        logger.debug(f"Device priority order: {available_devices}")
        
        # Track device load to spread SQs evenly
        device_load = Counter()
        
        # Create mapping - simple round-robin across available devices
        mapping = {}
        
        for sq in graph.sqs:
            device = self._place_sq_best_effort(sq, app_nodes, available_devices, device_load)
            mapping[sq.sq_name] = device
            device_load[device] += 1
        
        logger.info(f"Placement complete: {len(mapping)} SQs mapped across {len(set(mapping.values()))} devices")
        self._log_device_distribution(mapping, device_load)
        
        return mapping
    
    def _get_prioritized_devices(self, unified_graph, occupied_devices: Set[str]) -> List[str]:
        """
        Get devices prioritized for best-effort placement.
        
        Priority order:
        1. Unoccupied devices (available capacity)
        2. Occupied devices (can share if needed)
        
        In Phase 2, all devices are considered (best-effort is lowest priority,
        so it gets whatever is left after higher-priority apps place).
        """
        all_devices = list(unified_graph.ensembles.keys())
        
        # Separate unoccupied and occupied
        unoccupied = [d for d in all_devices if d not in occupied_devices]
        occupied = [d for d in all_devices if d in occupied_devices]
        
        # Prioritize unoccupied devices first
        prioritized = unoccupied + occupied
        
        logger.debug(f"Unoccupied devices: {unoccupied}")
        logger.debug(f"Occupied devices: {occupied}")
        
        return prioritized
    
    def _place_sq_best_effort(self, sq, nodes: List, prioritized_devices: List[str],
                              device_load: Counter) -> str:
        """
        Place SQ using best-effort strategy.
        
        Strategy:
        - Use least-loaded device from available compatible devices
        - Spread load evenly to avoid bottlenecks
        """
        # Find all nodes for this SQ
        sq_nodes = [n for n in nodes if n.sq.sq_name == sq.sq_name]
        
        if not sq_nodes:
            # Should not happen, but fallback to first device
            logger.warning(f"No nodes found for {sq.sq_name}, using default device")
            return prioritized_devices[0] if prioritized_devices else "default_device"
        
        # Find compatible devices for this SQ
        compatible_devices = [n.device for n in sq_nodes]
        
        # Filter to prioritized devices that are compatible
        available_compatible = [d for d in prioritized_devices if d in compatible_devices]
        
        if not available_compatible:
            # Fallback: use any compatible device
            logger.warning(f"No prioritized devices compatible with {sq.sq_name}, using any compatible")
            available_compatible = compatible_devices
        
        # Select least-loaded compatible device
        selected_device = min(available_compatible, key=lambda d: device_load[d])
        
        logger.debug(f"Placed {sq.sq_name} on {selected_device} (load: {device_load[selected_device]})")
        return selected_device
    
    def _log_device_distribution(self, mapping: Dict[str, str], device_load: Counter):
        """Log how SQs are distributed across devices."""
        logger.debug("Device load distribution:")
        for device, count in device_load.most_common():
            logger.debug(f"  {device}: {count} SQs")
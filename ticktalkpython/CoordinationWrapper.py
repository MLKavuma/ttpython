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
CoordinationWrapper manages concurrent placement coordination across multiple applications.

Phase 3 Implementation:
- Thread-based concurrent coordination
- Auto-detects coordinator type based on application characteristics
- Priority-based conflict resolution
- Parallel placement with blocking only on unavoidable conflicts
'''

from typing import Dict, Any, Set, List
import threading
from collections import defaultdict
from . import DebugLogger
from .StreamingCoordinator import StreamingCoordinator
from .RealTimeCoordinator import RealTimeCoordinator
from .BestEffortCoordinator import BestEffortCoordinator

logger = DebugLogger.get_logger('CoordinationWrapper')


class DeviceManager:
    """
    Thread-safe manager for device availability and conflict resolution.
    
    Tracks which devices are being used by which applications and handles
    priority-based conflict resolution when multiple apps want the same device.
    """
    
    def __init__(self, devices: List[str]):
        """
        Initialize device manager.
        
        :param devices: List of available device names
        """
        self.devices = devices
        self.lock = threading.Lock()
        
        # Track device usage: {device_name: [(app_id, sq_name, priority)]}
        self.device_usage = defaultdict(list)
        
        logger.debug(f"DeviceManager initialized with {len(devices)} devices")
    
    def can_use_device(self, device: str, app_id: str, priority: int) -> bool:
        """
        Check if an application can use a device.
        
        Device can be used if:
        - It's not occupied, OR
        - Only lower-priority apps are using it (can share/preempt)
        
        :param device: Device name
        :param app_id: Application requesting device
        :param priority: Application's priority
        :return: True if device can be used
        """
        with self.lock:
            if device not in self.device_usage or len(self.device_usage[device]) == 0:
                return True
            
            # Check if any higher-priority app is using this device
            for using_app_id, using_sq, using_priority in self.device_usage[device]:
                if using_priority > priority:
                    # Higher priority app is using it - cannot use
                    return False
            
            # No higher-priority apps using it - can share
            return True
    
    def claim_device(self, device: str, app_id: str, sq_name: str, priority: int):
        """
        Claim a device for an SQ.
        
        :param device: Device name
        :param app_id: Application ID
        :param sq_name: SQ name being placed
        :param priority: Application priority
        """
        with self.lock:
            self.device_usage[device].append((app_id, sq_name, priority))
            logger.debug(f"Device '{device}' claimed by {app_id}.{sq_name} (priority={priority})")
    
    def get_occupied_devices(self, exclude_priority: int = None) -> Set[str]:
        """
        Get set of devices occupied by apps with priority >= exclude_priority.
        
        :param exclude_priority: If provided, only return devices occupied by 
                                 apps with priority >= this value
        :return: Set of occupied device names
        """
        with self.lock:
            if exclude_priority is None:
                return set(self.device_usage.keys())
            
            occupied = set()
            for device, usage_list in self.device_usage.items():
                for app_id, sq_name, priority in usage_list:
                    if priority >= exclude_priority:
                        occupied.add(device)
                        break
            return occupied


class CoordinatorThread(threading.Thread):
    """
    Thread that runs a coordinator for one application.
    
    Places SQs concurrently with other applications, using DeviceManager
    for conflict resolution.
    """
    
    def __init__(self, coordinator, unified_graph, app_id: str, 
                 device_manager: DeviceManager, ensembles: Dict):
        """
        Initialize coordinator thread.
        
        :param coordinator: Coordinator instance (Streaming/RealTime/BestEffort)
        :param unified_graph: UnifiedPlacementGraph
        :param app_id: Application identifier
        :param device_manager: Shared DeviceManager for conflict resolution
        :param ensembles: Dictionary of ensemble information
        """
        super().__init__()
        self.coordinator = coordinator
        self.unified_graph = unified_graph
        self.app_id = app_id
        self.device_manager = device_manager
        self.ensembles = ensembles
        
        self.app_data = unified_graph.applications[app_id]
        self.priority = self.app_data['priority']
        
        self.mapping = None
        self.exception = None
        
        logger.debug(f"CoordinatorThread created for {app_id} (priority={self.priority})")
    
    def run(self):
        """Execute coordinator placement in thread."""
        try:
            logger.info(f"Thread started for {self.app_id}")
            
            # Get devices occupied by higher-priority apps
            occupied = self.device_manager.get_occupied_devices(
                exclude_priority=self.priority + 1
            )
            
            # Call coordinator to get placement
            self.mapping = self.coordinator.place(
                self.unified_graph,
                self.app_id,
                occupied_devices=occupied
            )
            
            # Claim devices in DeviceManager
            for sq_name, device in self.mapping.items():
                self.device_manager.claim_device(device, self.app_id, sq_name, self.priority)
            
            logger.info(f"Thread completed for {self.app_id}: {len(self.mapping)} SQs placed")
            
        except Exception as e:
            logger.error(f"Thread failed for {self.app_id}: {e}")
            self.exception = e


class CoordinationWrapper:
    """
    Coordinates concurrent placement of multiple applications with priority-based conflict resolution.
    
    Phase 3 Implementation:
    - Auto-detects coordinator type based on application characteristics
    - Launches coordinators concurrently in separate threads
    - Uses DeviceManager for thread-safe conflict resolution
    - Priority determines access to contested resources
    """
    
    def __init__(self):
        """Initialize the coordination wrapper."""
        logger.info("CoordinationWrapper initialized (Phase 3 concurrent implementation)")
    
    def coordinate(self, unified_graph, ensembles) -> Dict[str, Dict[str, str]]:
        """
        Coordinate concurrent placement of multiple applications.
        
        Phase 3 Behavior:
        - Auto-detect coordinator type for each application
        - Launch coordinators concurrently in threads
        - Resolve conflicts using priority-based DeviceManager
        - Applications place in parallel, blocking only on unavoidable conflicts
        
        :param unified_graph: UnifiedPlacementGraph containing all applications
        :type unified_graph: UnifiedPlacementGraph
        
        :param ensembles: Dictionary of available ensembles
        :type ensembles: Dict[str, TTEnsembleInfo]
        
        :return: Combined mapping for all applications
                 Format: {app_id: {sq_name: ensemble_name}}
        :rtype: Dict[str, Dict[str, str]]
        """
        logger.info(f"Starting concurrent coordination for {len(unified_graph.applications)} applications")
        
        # Create shared device manager
        device_manager = DeviceManager(list(ensembles.keys()))
        
        # Create coordinator threads for each application
        threads = []
        for app_id, app_data in unified_graph.applications.items():
            graph = app_data['graph']
            priority = app_data['priority']
            
            # Auto-detect coordinator type
            coordinator = self._select_coordinator(graph)
            logger.info(f"Application '{app_id}' (priority={priority}): "
                       f"Using {coordinator.__class__.__name__}")
            
            # Create thread
            thread = CoordinatorThread(
                coordinator, unified_graph, app_id, device_manager, ensembles
            )
            threads.append(thread)
        
        # Start all threads (concurrent placement)
        logger.info("Launching coordinator threads...")
        for thread in threads:
            thread.start()
        
        # Wait for all threads to complete
        logger.info("Waiting for all coordinators to complete...")
        for thread in threads:
            thread.join()
        
        # Check for exceptions
        for thread in threads:
            if thread.exception:
                raise thread.exception
        
        # Collect results
        combined_mapping = {}
        for thread in threads:
            combined_mapping[thread.app_id] = thread.mapping
        
        logger.info("Concurrent coordination complete")
        self._log_placement_summary(combined_mapping, device_manager)
        
        return combined_mapping
    
    def _select_coordinator(self, graph):
        """
        Auto-detect coordinator type based on application characteristics.
        
        Priority:
        1. Streaming: If any SQs are marked as streaming
        2. RealTime: If app has deadlines or timed firing rules
        3. BestEffort: Default fallback
        
        :param graph: TTGraph to analyze
        :return: Coordinator instance
        """
        # Check for streaming SQs
        has_streaming = any(sq.is_streaming for sq in graph.sqs)
        if has_streaming:
            logger.debug("Detected streaming application")
            return StreamingCoordinator()
        
        # Check for real-time requirements
        has_deadlines = len(graph.flattened_constraints) > 0
        has_timed_sqs = any(
            sq.firing_rule_type in ['Timed', 'TimedRetrigger'] 
            for sq in graph.sqs
        )
        
        if has_deadlines or has_timed_sqs:
            logger.debug("Detected real-time application")
            return RealTimeCoordinator()
        
        # Default to best-effort
        logger.debug("Using best-effort coordinator (default)")
        return BestEffortCoordinator()
    
    def _log_placement_summary(self, combined_mapping: Dict, device_manager: DeviceManager):
        """Log summary of placement results."""
        logger.info("=== Placement Summary ===")
        
        total_sqs = sum(len(mapping) for mapping in combined_mapping.values())
        logger.info(f"Total SQs placed: {total_sqs}")
        
        # Device usage summary
        device_counts = defaultdict(int)
        for app_id, mapping in combined_mapping.items():
            for sq_name, device in mapping.items():
                device_counts[device] += 1
        
        logger.info("Device usage:")
        for device, count in sorted(device_counts.items()):
            logger.info(f"  {device}: {count} SQs")
        
        # Per-app summary
        for app_id, mapping in combined_mapping.items():
            priority = device_manager.device_usage
            logger.info(f"  {app_id}: {len(mapping)} SQs placed")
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
RuntimeAdapter - Dynamic placement adaptation for device cluster changes.

Handles:
- Device failures (offline events)
- Device joins (new resources)
- Resource exhaustion (overload)
- Fast re-mapping (<200ms)
- Graceful degradation

Works with existing QPF infrastructure:
- Uses TaskCharacterizer metadata
- Compatible with UnifiedGraph mapping format
- Integrates with PlacementUtils constraint checking
"""

import yaml
import time
from typing import Dict, List, Set, Optional, Tuple
from collections import defaultdict
from .Ensemble import TTEnsembleInfo

from . import DebugLogger
logger = DebugLogger.get_logger('RuntimeAdapter')


class DeviceInfo:
    """
    Runtime device state information.
    Compatible with TTEnsembleInfo structure.
    """
    def __init__(self, device_id: str, ensemble_info: TTEnsembleInfo):
        self.device_id = device_id
        self.ensemble_info = ensemble_info  # Keep reference to TTEnsembleInfo
        self.capabilities = dict(ensemble_info.components)
        self.capabilities[device_id] = True
        self.status = 'online'  # online, offline, degraded
        self.current_tasks = []  # List of sq_names currently running
        self.last_heartbeat = time.time()
    
    def has_capability(self, capability: str) -> bool:
        """Check if device has a specific capability."""
        return self.capabilities.get(capability, False)
    
    def get_load(self) -> float:
        """Estimate current load (simple: count of tasks)."""
        return len(self.current_tasks)
    
    def can_accept_task(self, max_tasks: int = 10) -> bool:
        """Check if device can accept more tasks."""
        return self.status == 'online' and len(self.current_tasks) < max_tasks


class DeviceTopology:
    """
    Manages runtime device cluster state.
    Compatible with UnifiedGraph's ensemble structure.
    """
    def __init__(self, ensembles):
        """
        Initialize with deployment ensemble info.
        
        :param ensembles: Dict of ensembles - can be simple dicts or TTEnsembleInfo objects
        """
        from ticktalkpython.Query import TTEnsembleInfo

        self.devices = {}
        for device_id, ensemble_info in ensembles.items():
            # Convert simple dict to TTEnsembleInfo if needed
            if isinstance(ensemble_info, dict) and not isinstance(ensemble_info, TTEnsembleInfo):
                # Create proper TTEnsembleInfo from dict
                ensemble_obj = TTEnsembleInfo(device_id, None, ensemble_info)
            else:
                ensemble_obj = ensemble_info
            self.devices[device_id] = DeviceInfo(device_id, ensemble_obj)
        
        logger.info(f"DeviceTopology initialized with {len(self.devices)} devices")
    
    def mark_offline(self, device_id: str):
        """Mark device as offline (failure detected)."""
        if device_id in self.devices:
            self.devices[device_id].status = 'offline'
            logger.warning(f"Device {device_id} marked OFFLINE")
    
    def mark_online(self, device_id: str):
        """Mark device as online (recovery or new join)."""
        if device_id in self.devices:
            self.devices[device_id].status = 'online'
            logger.info(f"Device {device_id} marked ONLINE")
    
    def add_device(self, device_id: str, ensemble_info: TTEnsembleInfo):
        """Add new device to topology (runtime join)."""
        if device_id not in self.devices:
            self.devices[device_id] = DeviceInfo(device_id, ensemble_info)
            logger.info(f"New device {device_id} added to topology")
    
    def get_online_devices(self) -> List[DeviceInfo]:
        """Get all currently online devices."""
        return [d for d in self.devices.values() if d.status == 'online']
    
    def get_devices_with_capability(self, capability: str) -> List[DeviceInfo]:
        """Get online devices with specific capability."""
        return [d for d in self.get_online_devices() if d.has_capability(capability)]
    
    def get_tasks_on_device(self, device_id: str) -> List[str]:
        """Get tasks currently running on device."""
        if device_id in self.devices:
            return self.devices[device_id].current_tasks
        return []
    
    def update_task_placement(self, device_id: str, task_id: str):
        """Record that task is now on device."""
        if device_id in self.devices:
            if task_id not in self.devices[device_id].current_tasks:
                self.devices[device_id].current_tasks.append(task_id)
    
    def remove_task_from_device(self, device_id: str, task_id: str):
        """Remove task from device (migration or completion)."""
        if device_id in self.devices:
            if task_id in self.devices[device_id].current_tasks:
                self.devices[device_id].current_tasks.remove(task_id)


class ConstraintEngine:
    """
    Fast constraint checking using existing PlacementUtils.
    Compatible with TTPython constraint system.
    """
    def __init__(self, task_profiles: Dict):
        """
        Initialize with task characterization data.
        
        :param task_profiles: Task profiles from TaskCharacterizer
        """
        self.task_profiles = task_profiles
    
    def check_feasibility(self, task_id: str, device_info: DeviceInfo) -> bool:
        """
        Check if task can run on device (constraint satisfaction).
        Uses PlacementUtils for compatibility.
        
        :param task_id: Task identifier (sq_name)
        :param device_info: Target device
        :return: True if constraints satisfied
        """
        if task_id not in self.task_profiles:
            logger.warning(f"No profile for task {task_id}, assuming feasible")
            return True
        
        profile = self.task_profiles[task_id]
        constraints = profile.get('constraints', [])
        
        # Check each constraint against device capabilities
        for constraint in constraints:
            if not device_info.has_capability(constraint):
                return False
        
        return True
    
    def filter_valid_devices(self, task_id: str, 
                           devices: List[DeviceInfo]) -> List[DeviceInfo]:
        """
        Filter devices that satisfy task's constraints.
        
        :param task_id: Task identifier
        :param devices: Candidate devices
        :return: Valid devices for this task
        """
        return [d for d in devices if self.check_feasibility(task_id, d)]


class PatternMatcher:
    """
    Applies placement patterns from QPF as heuristics.
    """
    def __init__(self, patterns: List[Dict]):
        """
        Initialize with placement patterns from TaskCharacterizer.
        
        :param patterns: List of pattern dicts
        """
        self.patterns = patterns
        self.colocate_pairs = self._extract_colocate_pairs()
        self.priority_tasks = self._extract_priority_tasks()
    
    def _extract_colocate_pairs(self) -> List[Tuple[str, str]]:
        """Extract task pairs that should be co-located."""
        pairs = []
        for pattern in self.patterns:
            if pattern.get('name') == 'colocate_high_communication':
                pairs.extend(pattern.get('task_pairs', []))
        return pairs
    
    def _extract_priority_tasks(self) -> Set[str]:
        """Extract tasks that should get priority placement."""
        priority = set()
        for pattern in self.patterns:
            if pattern.get('name') == 'critical_path_priority':
                priority.update(pattern.get('tasks', []))
        return priority
    
    def score_placement(self, task_id: str, device_info: DeviceInfo, 
                       current_mapping: Dict[str, str]) -> float:
        """
        Score a potential placement using patterns.
        Higher score = better placement.
        
        :param task_id: Task to place
        :param device_info: Candidate device
        :param current_mapping: Current task placements {task_id: device_id}
        :return: Score (0.0 to 1.0)
        """
        score = 0.5  # Base score
        
        # Bonus for co-location with communicating tasks
        for pair in self.colocate_pairs:
            if task_id in pair:
                partner = pair[0] if pair[1] == task_id else pair[1]
                if current_mapping.get(partner) == device_info.device_id:
                    score += 0.3
                    logger.debug(f"  Co-location bonus: {task_id} with {partner}")
                    break
        
        # Bonus for low device load
        load_factor = device_info.get_load() / 10.0  # Normalize to 0-1
        score += (1.0 - load_factor) * 0.2
        
        # Priority tasks get small bonus
        if task_id in self.priority_tasks:
            score += 0.1
        
        return min(score, 1.0)


class PlacementSolver:
    """
    Greedy placement solver with bounded search.
    Compatible with existing mapping format.
    """
    def __init__(self, constraint_engine: ConstraintEngine,
                 pattern_matcher: PatternMatcher):
        self.constraint_engine = constraint_engine
        self.pattern_matcher = pattern_matcher
    
    def assign(self, orphaned_tasks: List[str], 
              available_devices: List[DeviceInfo],
              current_mapping: Dict[str, str],
              task_profiles: Dict) -> Dict[str, str]:
        """
        Assign orphaned tasks to devices (greedy with heuristics).
        
        :param orphaned_tasks: Tasks needing placement
        :param available_devices: Online devices
        :param current_mapping: Current placements
        :param task_profiles: Task metadata
        :return: New mapping updates {task_id: device_id}
        """
        new_assignments = {}
        
        # Sort orphaned tasks by criticality
        sorted_tasks = sorted(
            orphaned_tasks,
            key=lambda t: self._criticality_rank(t, task_profiles),
            reverse=True
        )
        
        for task_id in sorted_tasks:
            # Find valid devices (constraint satisfaction)
            valid_devices = self.constraint_engine.filter_valid_devices(
                task_id, available_devices
            )
            
            if not valid_devices:
                logger.error(f"No valid device for {task_id}! Task cannot be placed.")
                continue
            
            # Score each valid device using patterns
            scored = []
            for device in valid_devices:
                if device.can_accept_task():
                    score = self.pattern_matcher.score_placement(
                        task_id, device, current_mapping
                    )
                    scored.append((device, score))
            
            if not scored:
                logger.warning(f"No available device for {task_id} (all at capacity)")
                continue
            
            # Pick best scored device (greedy)
            best_device, best_score = max(scored, key=lambda x: x[1])
            new_assignments[task_id] = best_device.device_id
            
            # Update device load immediately for next iteration
            best_device.current_tasks.append(task_id)
            current_mapping[task_id] = best_device.device_id
            
            logger.info(f"Assigned {task_id} → {best_device.device_id} (score={best_score:.2f})")
        
        return new_assignments
    
    def _criticality_rank(self, task_id: str, task_profiles: Dict) -> int:
        """Convert criticality to numeric rank."""
        if task_id not in task_profiles:
            return 1
        
        criticality = task_profiles[task_id].get('criticality', 'normal')
        ranks = {'essential': 3, 'important': 2, 'normal': 1, 'optional': 0}
        return ranks.get(criticality, 1)


class RuntimeAdapter:
    """
    Main runtime adaptation coordinator.
    Integrates all components for fast dynamic placement.
    """
    def __init__(self, characterization_data=None, initial_topology=None, initial_mapping=None):
        """Initialize with embedded TTGraph metadata instead of external files."""
        self.characterization_data = characterization_data or {}
        self.current_topology = initial_topology or {}
        self.current_mapping = initial_mapping or {}
        self.adaptation_count = 0
        self.remapping_times = []
        self.patterns = []
        self.logger = logger

        # Use embedded characterization data
        self.task_profiles = self.characterization_data
        self.task_profiles = self.characterization_data


        # Initialize components
        self.topology = DeviceTopology(self.current_topology)
        self.constraint_engine = ConstraintEngine(self.task_profiles)
        self.pattern_matcher = PatternMatcher(self.patterns)
        self.placement_solver = PlacementSolver(
            self.constraint_engine, 
            self.pattern_matcher
        )

        # Update topology with initial placement
        if self.current_mapping:
            for task_id, device_id in self.current_mapping.items():
                self.topology.update_task_placement(device_id, task_id)
        
        logger.info(f"RuntimeAdapter initialized: {len(self.task_profiles)} tasks, "
                    f"{len(self.topology.devices)} devices")
    
    def on_device_failure(self, failed_device, current_mapping, available_topology):
        """Handle device failure with criticality-aware remapping."""
        import time
        start_time = time.time()
    
        # Find affected SQs
        affected_sqs = [sq for sq, device in current_mapping.items() if device == failed_device]
        if not affected_sqs:
            return current_mapping
    
        # Prioritize by criticality
        essential_sqs = []
        important_sqs = []
        normal_sqs = []
    
        for sq_name in affected_sqs:
            criticality = self.characterization_data.get(sq_name, {}).get('criticality', 'important')
            if criticality == 'essential':
                essential_sqs.append(sq_name)
            elif criticality == 'important':
                important_sqs.append(sq_name)
            else:
                normal_sqs.append(sq_name)
    
        # Create new mapping
        new_mapping = current_mapping.copy()
        for sq_name in affected_sqs:
            del new_mapping[sq_name]
    
        available_devices = [d for d in available_topology.keys() if d != failed_device]
        if not available_devices:
            return None
    
        # Remap by priority with resource checking
        remapped_count = 0
        for sq_list, priority_name in [(essential_sqs, 'essential'), (important_sqs, 'important'), (normal_sqs, 'normal')]:
            if priority_name == 'normal' and len(available_devices) < 2:
                # Skip normal priority tasks if limited devices (graceful degradation)
                continue

            for sq_name in sq_list:
                # Check resource capacity before assignment
                if self._check_device_capacity(available_devices):
                    device_loads = {d: sum(1 for v in new_mapping.values() if v == d) for d in available_devices}
                    best_device = min(device_loads.keys(), key=lambda d: device_loads[d])
                    new_mapping[sq_name] = best_device
                    remapped_count += 1
                else:
                    self.logger.warning(f"No capacity for {sq_name} ({priority_name}) - leaving unassigned")
    
        self.remapping_times.append(time.time() - start_time)
        self.adaptation_count += 1
        return new_mapping
    
    def _check_device_capacity(self, available_devices):
        """Check if devices have capacity for more tasks."""
        max_tasks_per_device = 5  # Simple capacity limit
        current_loads = {d: 0 for d in available_devices}
    
        # Count current task assignments
        for device in self.current_mapping.values():
            if device in current_loads:
                current_loads[device] += 1
    
        # Return True if any device has capacity
        return any(load < max_tasks_per_device for load in current_loads.values())

    def on_device_join(self, device_id: str, ensemble_info: TTEnsembleInfo) -> Dict[str, str]:
        """
        Handle new device joining cluster.
        
        :param device_id: New device
        :param ensemble_info: Device capabilities
        :return: Optional rebalancing mapping
        """
        logger.info(f"New device joined: {device_id}")
        
        # Add to topology
        self.topology.add_device(device_id, ensemble_info)
        
        # For now, just acknowledge (opportunistic rebalancing could be added)
        logger.info("Device added to topology. No immediate rebalancing.")
        return {}
    
    def _adapt_placement(self, orphaned_tasks: List[str]) -> Dict[str, str]:
        """
        Core adaptation logic: re-map orphaned tasks.
        
        :param orphaned_tasks: Tasks needing new placement
        :return: New mapping {task_id: device_id}
        """
        start_time = time.time()
        
        # Get available devices
        available_devices = self.topology.get_online_devices()
        if not available_devices:
            logger.error("No online devices available!")
            return {}
        
        # Run placement solver
        new_assignments = self.placement_solver.assign(
            orphaned_tasks,
            available_devices,
            self.current_mapping,
            self.task_profiles
        )
        
        # Update current mapping
        for task_id, device_id in new_assignments.items():
            old_device = self.current_mapping.get(task_id)
            if old_device:
                self.topology.remove_task_from_device(old_device, task_id)
            
            self.current_mapping[task_id] = device_id
            self.topology.update_task_placement(device_id, task_id)
        
        elapsed = (time.time() - start_time) * 1000  # Convert to ms
        logger.info(f"Adaptation complete: {len(new_assignments)} tasks remapped in {elapsed:.1f}ms")
        
        return new_assignments
    
    def get_current_mapping(self) -> Dict[str, str]:
        """
        Get current task placement.
        Compatible with existing mapping format.
        
        :return: {sq_name: device_name}
        """
        return self.current_mapping.copy()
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
from typing import Dict, List, Set, Optional, Tuple, Any
from collections import defaultdict
from .Ensemble import TTEnsembleInfo
from enum import Enum

from . import DebugLogger
logger = DebugLogger.get_logger('RuntimeAdapter')


class DeploymentStrategy(Enum):
    """Deployment strategy determines runtime adaptation behavior."""
    QPF = "qpf"           # Constraint-aware + optimized placement alternatives
    STATIC = "static"     # Constraint-aware + first compatible device
    RANDOM = "random"     # No constraints + random selection
    TRIVIAL = "trivial"   # No constraints + any available device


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
    def __init__(self, characterization_data: Optional[Dict] = None, 
                 initial_topology: Optional[Dict] = None, 
                 initial_mapping: Optional[Dict[str, str]] = None, 
                 deployment_strategy: str = "static",
                 placement_alternatives: Optional[Dict[str, List[Dict]]] = None,
                 optimization_objective: str = "makespan",
                 graph: Optional[Any] = None):
        """
        Initialize RuntimeAdapter with strategy-aware adaptation support.
        
        :param characterization_data: Task profiles from TaskCharacterizer
        :param initial_topology: Dict of ensembles {device_id: TTEnsembleInfo}
        :param initial_mapping: Initial task placement {sq_name: device_id}
        :param deployment_strategy: One of 'qpf', 'static', 'random', 'trivial'
        :param placement_alternatives: QPF-computed ranked alternatives per task
                                       {sq_name: [{'device': str, 'score': float, 'rank': int}, ...]}
        :param optimization_objective: 'makespan' or 'energy' (for QPF selection)
        :param graph: The compiled TTGraph (needed for constraint access)
        """
        self.characterization_data = characterization_data or {}
        self.current_topology = initial_topology or {}
        self.current_mapping = initial_mapping or {}
        self.adaptation_count = 0
        self.remapping_times = []
        self.patterns = []
        self.logger = logger
        
        # Strategy-aware adaptation
        self.deployment_strategy = DeploymentStrategy(deployment_strategy.lower())
        self.placement_alternatives = placement_alternatives or {}
        self.optimization_objective = optimization_objective
        self.graph = graph  # For constraint access
        
        # Build SQ constraints lookup from graph
        self.sq_constraints = {}
        if self.graph:
            for sq in self.graph.sqs:
                self.sq_constraints[sq.sq_name] = getattr(sq, 'constraints', None) or []
        
        # Use embedded characterization data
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
        
        logger.info(f"RuntimeAdapter initialized: strategy={self.deployment_strategy.value}, "
                    f"{len(self.task_profiles)} tasks, {len(self.topology.devices)} devices")
        if self.deployment_strategy == DeploymentStrategy.QPF:
            logger.info(f"  QPF mode: {len(self.placement_alternatives)} tasks with alternatives, "
                       f"objective={self.optimization_objective}")
            
    def _check_device_compatibility(self, sq_name: str, device_id: str, 
                                     ensemble_info) -> bool:
        """
        Check if a device satisfies the task's constraints.
        
        Uses TTQuery constraint checking (same as Mapper.py static_mapping).
        Only applies for QPF and Static strategies.
        
        :param sq_name: Task name
        :param device_id: Target device ID
        :param ensemble_info: TTEnsembleInfo for the device
        :return: True if device satisfies all constraints
        """
        if self.deployment_strategy in (DeploymentStrategy.RANDOM, DeploymentStrategy.TRIVIAL):
            # These strategies don't check constraints
            return True
        
        constraints = self.sq_constraints.get(sq_name, [])
        if not constraints:
            # No constraints = any device is compatible
            return True
        
        try:
            from ticktalkpython.Query import TTQuery, QueryOp
            query = TTQuery(constraints, QueryOp.AND)
            return query.test(ensemble_info)
        except Exception as e:
            self.logger.warning(f"Constraint check failed for {sq_name} on {device_id}: {e}")
            # Fail-safe: assume compatible if check fails
            return True
    
    def _filter_compatible_devices(self, sq_name: str, 
                                    available_devices: List[str],
                                    available_topology: Dict) -> List[str]:
        """
        Filter devices to only those satisfying task constraints.
        
        :param sq_name: Task name
        :param available_devices: List of candidate device IDs
        :param available_topology: {device_id: TTEnsembleInfo}
        :return: List of compatible device IDs
        """
        if self.deployment_strategy in (DeploymentStrategy.RANDOM, DeploymentStrategy.TRIVIAL):
            # No constraint filtering for these strategies
            return available_devices
        
        compatible = []
        for device_id in available_devices:
            ensemble_info = available_topology.get(device_id)
            if ensemble_info and self._check_device_compatibility(sq_name, device_id, ensemble_info):
                compatible.append(device_id)
        
        return compatible
    
    def _select_device_for_task(self, sq_name: str, 
                                 compatible_devices: List[str],
                                 device_loads: Dict[str, int]) -> Optional[str]:
        """
        Select the best device for a task based on deployment strategy.
        
        :param sq_name: Task name
        :param compatible_devices: Devices that satisfy constraints
        :param device_loads: Current task count per device {device_id: count}
        :return: Selected device ID or None
        """
        if not compatible_devices:
            return None
        
        if self.deployment_strategy == DeploymentStrategy.QPF:
            return self._select_device_qpf(sq_name, compatible_devices, device_loads)
        elif self.deployment_strategy == DeploymentStrategy.STATIC:
            return self._select_device_static(sq_name, compatible_devices, device_loads)
        elif self.deployment_strategy == DeploymentStrategy.RANDOM:
            return self._select_device_random(sq_name, compatible_devices, device_loads)
        elif self.deployment_strategy == DeploymentStrategy.TRIVIAL:
            return self._select_device_trivial(sq_name, compatible_devices)
        else:
            # Fallback to first available
            return compatible_devices[0]
    
    def _select_device_qpf(self, sq_name: str, 
                           compatible_devices: List[str],
                           device_loads: Dict[str, int]) -> Optional[str]:
        """
        QPF strategy: Select device with best pre-computed score.
        
        Uses placement alternatives computed during QPF optimization.
        Falls back to load-balanced selection if no alternatives available.
        """
        alternatives = self.placement_alternatives.get(sq_name, [])
        
        if alternatives:
            # Filter alternatives to only compatible and available devices
            for alt in alternatives:  # Already sorted by rank/score
                device = alt['device']
                if device in compatible_devices:
                    # Check load balancing - don't overload devices
                    if device_loads.get(device, 0) < 10:  # Max 10 tasks per device
                        self.logger.debug(f"QPF selection for {sq_name}: {device} "
                                         f"(rank={alt['rank']}, score={alt['score']:.4f})")
                        return device
        
        # Fallback: load-balanced selection among compatible devices
        self.logger.debug(f"QPF fallback to load-balanced for {sq_name}")
        return self._select_least_loaded(compatible_devices, device_loads)
    
    def _select_device_static(self, sq_name: str,
                              compatible_devices: List[str],
                              device_loads: Dict[str, int]) -> Optional[str]:
        """
        Static strategy: Select first compatible device with load balancing.
        
        Mimics Mapper.py static_mapping behavior but considers load.
        """
        # Sort by load, then take first (deterministic)
        sorted_by_load = sorted(compatible_devices, 
                                key=lambda d: device_loads.get(d, 0))
        
        if sorted_by_load:
            selected = sorted_by_load[0]
            self.logger.debug(f"Static selection for {sq_name}: {selected} "
                             f"(first compatible, load={device_loads.get(selected, 0)})")
            return selected
        return None
    
    def _select_device_random(self, sq_name: str,
                              compatible_devices: List[str],
                              device_loads: Dict[str, int]) -> Optional[str]:
        """
        Random strategy: Random selection with load balancing consideration.
        """
        import random
        
        # Filter out heavily loaded devices
        candidates = [d for d in compatible_devices 
                     if device_loads.get(d, 0) < 10]
        
        if not candidates:
            candidates = compatible_devices  # Fall back to all if all loaded
        
        if candidates:
            selected = random.choice(candidates)
            self.logger.debug(f"Random selection for {sq_name}: {selected}")
            return selected
        return None
    
    def _select_device_trivial(self, sq_name: str,
                               available_devices: List[str]) -> Optional[str]:
        """
        Trivial strategy: Any available device (no load balancing).
        """
        if available_devices:
            selected = available_devices[0]
            self.logger.debug(f"Trivial selection for {sq_name}: {selected}")
            return selected
        return None
    
    def _select_least_loaded(self, devices: List[str], 
                             device_loads: Dict[str, int]) -> Optional[str]:
        """Helper: Select least loaded device from list."""
        if not devices:
            return None
        
        min_load = min(device_loads.get(d, 0) for d in devices)
        least_loaded = [d for d in devices if device_loads.get(d, 0) == min_load]
        return least_loaded[0] if least_loaded else devices[0]
    
    def on_device_failure(self, failed_device: str, current_mapping: Dict[str, str],
                          available_topology: Dict, device_states: Optional[Dict] = None) -> Optional[Dict[str, Optional[str]]]:
        """
        Handle device failure with strategy-aware remapping.
        
        Adaptation behavior depends on deployment strategy:
        - QPF: Constraints → Load balance → Best from stored rankings
        - Static: Constraints → Load balance → First compatible
        - Random: Load balance → Random selection
        - Trivial: Any available device (no other considerations)
        
        :param failed_device: ID of the failed device
        :param current_mapping: Current task placement {sq_name: device_id}
        :param available_topology: Available devices {device_id: TTEnsembleInfo}
        :param device_states: Optional device states for validation
        :return: New mapping or None if adaptation failed
        """
        import time
        start_time = time.time()

        # Validate device is actually failed
        if device_states:
            device_state = device_states.get(failed_device, 'UNKNOWN')
            if device_state != 'FAILED':
                self.logger.info(f"Skipping adaptation for {failed_device} - state: {device_state}")
                # Convert to compatible return type (no changes needed)
                unchanged: Dict[str, Optional[str]] = dict(current_mapping)
                return unchanged

        # Identify orphaned tasks
        affected_sqs = [
            sq for sq, device in current_mapping.items()
            if device == failed_device
        ]

        if not affected_sqs:
            self.logger.info(f"No tasks on failed device {failed_device}")
            # Convert to compatible return type (no changes needed)
            unchanged: Dict[str, Optional[str]] = dict(current_mapping)
            return unchanged

        # Log orphaned SQs with criticality
        for sq in affected_sqs:
            crit = self.characterization_data.get(sq, {}).get('criticality', 'unknown')
            self.logger.info(
                f"[ADAPTATION] SQ orphaned: sq={sq}, failed_device={failed_device}, "
                f"criticality={crit}, strategy={self.deployment_strategy.value}"
            )
        
        self.logger.info(f"Found {len(affected_sqs)} tasks on failed device {failed_device}")

        # Get available devices (excluding failed)
        available_devices = [d for d in available_topology.keys() if d != failed_device]
        
        if not available_devices:
            self.logger.error("No available devices for remapping!")
            return None

        # Handle trivial strategy specially (no criticality, no constraints)
        if self.deployment_strategy == DeploymentStrategy.TRIVIAL:
            return self._trivial_adaptation(affected_sqs, current_mapping, available_devices)

        # For other strategies: prioritize by criticality
        essential_sqs = []
        important_sqs = []
        normal_sqs = []

        for sq_name in affected_sqs:
            criticality = self.characterization_data.get(sq_name, {}).get('criticality', 'normal')
            if criticality == 'essential':
                essential_sqs.append(sq_name)
            elif criticality == 'important':
                important_sqs.append(sq_name)
            else:
                normal_sqs.append(sq_name)

        # Create new mapping
        new_mapping: Dict[str, Optional[str]] = dict(current_mapping)
        for sq_name in affected_sqs:
            del new_mapping[sq_name]

        # Track device loads
        device_loads = {d: sum(1 for v in new_mapping.values() if v == d) 
                       for d in available_devices}

        # Remap by priority
        remapped_count = 0
        
        for sq_list, priority_name in [(essential_sqs, 'essential'), 
                                        (important_sqs, 'important'), 
                                        (normal_sqs, 'normal')]:
            for sq_name in sq_list:
                # Filter to compatible devices (constraint checking)
                compatible_devices = self._filter_compatible_devices(
                    sq_name, available_devices, available_topology
                )
                
                if not compatible_devices:
                    self.logger.warning(
                        f"No compatible devices for {sq_name} ({priority_name}) - "
                        f"marking as degraded"
                    )
                    new_mapping[sq_name] = None  # Graceful degradation
                    continue
                
                # Check capacity for normal tasks (graceful degradation)
                if priority_name == 'normal':
                    if not self._has_remaining_capacity(device_loads):
                        new_mapping[sq_name] = None
                        self.logger.info(
                            f"[DEGRADED] SQ marked inactive: sq={sq_name}, "
                            f"criticality=normal, reason=capacity_exhausted"
                        )
                        continue
                
                # Select device based on strategy
                selected_device = self._select_device_for_task(
                    sq_name, compatible_devices, device_loads
                )
                
                if selected_device:
                    new_mapping[sq_name] = selected_device
                    device_loads[selected_device] = device_loads.get(selected_device, 0) + 1
                    remapped_count += 1
                    
                    self.logger.info(
                        f"[ADAPTATION] SQ reassigned: sq={sq_name}, "
                        f"new_device={selected_device}, criticality={priority_name}, "
                        f"strategy={self.deployment_strategy.value}"
                    )
                else:
                    new_mapping[sq_name] = None
                    self.logger.warning(
                        f"Could not find device for {sq_name} ({priority_name})"
                    )

        # Record adaptation metrics
        self.last_adaptation = {
            'device': failed_device,
            'timestamp': time.time(),
            'type': 'failure_recovery',
            'strategy': self.deployment_strategy.value,
            'remapped_count': remapped_count,
            'total_affected': len(affected_sqs)
        }

        elapsed_ms = (time.time() - start_time) * 1000
        self.remapping_times.append(elapsed_ms)
        self.adaptation_count += 1
        
        self.logger.info(
            f"Adaptation complete: {remapped_count}/{len(affected_sqs)} tasks remapped "
            f"in {elapsed_ms:.2f}ms using {self.deployment_strategy.value} strategy"
        )

        return new_mapping

    def _trivial_adaptation(self, affected_sqs: List[str], 
                            current_mapping: Dict[str, str],
                            available_devices: List[str]) -> Dict[str, Optional[str]]:
        """
        Trivial strategy adaptation: place all tasks on any available device.
        
        No criticality consideration, no constraints, no load balancing.
        Just survival mode.
        """
        new_mapping: Dict[str, Optional[str]] = dict(current_mapping)
        
        for sq_name in affected_sqs:
            del new_mapping[sq_name]
        
        # Just pick the first available device for all tasks
        target_device = available_devices[0]
        
        for sq_name in affected_sqs:
            new_mapping[sq_name] = target_device
            self.logger.info(
                f"[TRIVIAL] SQ reassigned: sq={sq_name}, new_device={target_device}"
            )
        
        return new_mapping

    def _has_remaining_capacity(self, device_loads: Dict[str, int], 
                                max_per_device: int = 10) -> bool:
        """Check if any device has remaining capacity."""
        return any(load < max_per_device for load in device_loads.values())
    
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
    
    def cancel_ongoing_adaptation(self, device_id):
        """Cancel ongoing adaptation if device recovers quickly."""
        if hasattr(self, 'last_adaptation'):
            last_adapt = self.last_adaptation
            if (last_adapt.get('device') == device_id and 
                time.time() - last_adapt.get('timestamp', 0) < 5.0):  # 5 second window
                self.logger.info(f"Cancelling adaptation for recovered device {device_id}")
                return True
        return False
    
    def evaluate_migration_opportunities(self, recovered_device, current_mapping, available_topology):
        """Evaluate opportunities to migrate tasks back to recovered device."""
        migration_candidates = []
    
        # Get device capabilities
        if recovered_device not in available_topology:
            return migration_candidates
        
        recovered_ensemble = available_topology[recovered_device]
    
        # Assess each current task placement for migration potential
        for sq_name, current_device in current_mapping.items():
            if current_device == recovered_device:
                continue  # Already on recovered device
            
            # Get task characteristics
            task_criticality = self._get_task_criticality(sq_name)
        
            # Calculate migration benefit
            benefit = self._calculate_migration_benefit(
                sq_name, current_device, recovered_device, current_mapping
            )
        
            # Apply 10% threshold
            if benefit >= 10.0: # new performance data > current performance data
                migration_candidates.append({
                    'sq_name': sq_name,
                    'current_device': current_device,
                    'target_device': recovered_device,
                    'benefit': benefit,
                    'criticality': task_criticality,
                    'criticality_priority': self._get_criticality_priority(task_criticality)
                })
    
        return migration_candidates

    def _calculate_migration_benefit(self, sq_name, current_device, target_device, current_mapping):
        """Calculate percentage benefit of migrating task to target device."""
        # Get task execution characteristics
        task_char = self.characterization_data.get(sq_name, {})
        exec_estimates = task_char.get('execution_time_estimates', {})
    
        # Get execution times
        current_exec_time = exec_estimates.get(current_device, exec_estimates.get('default', 0.01))
        target_exec_time = exec_estimates.get(target_device, exec_estimates.get('default', 0.01))
    
        if current_exec_time <= 0:
            return 0.0
        
        # Calculate improvement percentage
        improvement = ((current_exec_time - target_exec_time) / current_exec_time) * 100
    
        # Consider communication costs
        comm_penalty = self._calculate_communication_penalty(
            sq_name, current_device, target_device, current_mapping
        )
    
        net_benefit = improvement - comm_penalty
        return max(net_benefit, 0.0)

    def _calculate_communication_penalty(self, sq_name, current_device, target_device, current_mapping):
        """Calculate communication cost penalty for migration."""
        # Simple heuristic: penalty if migration increases inter-device communication
    
        # Count current same-device communications
        current_same_device = 0
        target_same_device = 0
    
        # This is simplified - in practice would analyze actual SQ dependencies
        for other_sq, other_device in current_mapping.items():
            if other_sq == sq_name:
                continue
            
            # Assume some probability of communication between tasks
            if other_device == current_device:
                current_same_device += 1
            elif other_device == target_device:
                target_same_device += 1
    
        # Penalty if migration reduces co-location
        if current_same_device > target_same_device:
            return 5.0  # 5% penalty for increased communication
    
        return 0.0

    def _get_task_criticality(self, sq_name):
        """Get task criticality from characterization data."""
        task_char = self.characterization_data.get(sq_name, {})
        return task_char.get('criticality', 'normal')

    def _get_criticality_priority(self, criticality):
        """Convert criticality to numeric priority."""
        priorities = {'essential': 3, 'important': 2, 'normal': 1}
        return priorities.get(criticality, 1)

    def update_task_mapping(self, sq_name, new_device):
        """Update task mapping after migration."""
        if hasattr(self, 'current_mapping'):
            old_device = self.current_mapping.get(sq_name, 'unknown')
            self.current_mapping[sq_name] = new_device
            self.logger.debug(f"Task mapping updated: {sq_name} {old_device} → {new_device}")

    def evaluate_new_device_migrations(self, new_device, available_topology):
        """Evaluate migration opportunities for newly joined device."""
        migration_candidates = []
    
        if not hasattr(self, 'current_mapping') or not self.current_mapping:
            return migration_candidates
        
        # Get new device info
        if new_device not in available_topology:
            return migration_candidates
        
        new_ensemble = available_topology[new_device]
        device_type = new_ensemble.components.get('type', 'default')
    
        # Assess each current task for migration potential
        for sq_name, current_device in self.current_mapping.items():
            # Skip if already on new device
            if current_device == new_device:
                continue
            
            # Calculate migration benefit
            benefit = self._calculate_new_device_migration_benefit(
                sq_name, current_device, device_type
            )
        
            # Apply 10% threshold
            if benefit >= 10.0:
                task_criticality = self._get_task_criticality(sq_name)
            
                migration_candidates.append({
                    'sq_name': sq_name,
                    'current_device': current_device,
                    'target_device': new_device,
                    'benefit': benefit,
                    'criticality': task_criticality,
                    'criticality_priority': self._get_criticality_priority(task_criticality)
                })
    
        # Sort by criticality and benefit
        migration_candidates.sort(
            key=lambda x: (x['criticality_priority'], x['benefit']), 
            reverse=True
        )
    
        return migration_candidates

    def _calculate_new_device_migration_benefit(self, sq_name, current_device, new_device_type):
        """Calculate benefit of migrating task to new device type."""
        # Get task execution characteristics
        task_char = self.characterization_data.get(sq_name, {})
        exec_estimates = task_char.get('execution_time_estimates', {})
    
        # Get execution times  
        current_exec_time = exec_estimates.get('default', 0.01)  # Simplified fallback
        new_device_exec_time = exec_estimates.get(new_device_type, exec_estimates.get('default', 0.01))
    
        if current_exec_time <= 0:
            return 0.0
        
        # Calculate improvement percentage
        improvement = ((current_exec_time - new_device_exec_time) / current_exec_time) * 100
    
        # Conservative approach - slight penalty for disruption
        disruption_penalty = 2.0  # 2% penalty for migration disruption
        net_benefit = improvement - disruption_penalty
    
        return max(net_benefit, 0.0)

    def evaluate_opportunistic_migrations(self, available_devices):
        """Evaluate opportunistic migrations during natural events."""
        opportunities = []
    
        if not hasattr(self, 'current_mapping'):
            return opportunities
        
        # Check for underutilized high-performance devices
        device_loads = {}
        for sq_name, device in self.current_mapping.items():
            device_loads[device] = device_loads.get(device, 0) + 1
    
        # Find available devices that could provide benefits
        for device_name, ensemble_info in available_devices.items():
            if device_name not in device_loads:  # Unused device
                device_type = ensemble_info.components.get('type', 'default')
            
                # Find tasks that could benefit from this device
                for sq_name, current_device in self.current_mapping.items():
                    benefit = self._calculate_new_device_migration_benefit(
                        sq_name, current_device, device_type
                    )
                
                    if benefit >= 10.0:
                        opportunities.append({
                            'sq_name': sq_name,
                            'current_device': current_device,
                            'target_device': device_name,
                            'benefit': benefit,
                            'opportunity_type': 'underutilized_device'
                        })
    
        return opportunities
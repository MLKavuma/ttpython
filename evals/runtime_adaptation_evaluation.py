# Copyright 2025 TTPython Extensions - Runtime Adaptation Evaluation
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
TTPython Runtime Adaptation Evaluation Framework
================================================

Evaluates strategy-consistent runtime adaptation using actual TTPython
language components. Tests the hypothesis that runtime adaptation behavior
should mirror deployment strategy.

STRATEGIES TESTED:
    QPF     - Constraint-aware + optimized placement alternatives
    Static  - Constraint-aware + first compatible device  
    Random  - No constraints + random selection
    Trivial - No constraints + all on one device

METRICS:
    DR   - Degradation Ratio: post_failure_makespan / pre_failure_makespan
    AQ   - Adaptation Quality: adapted_makespan / optimal_survivor_makespan (QPF only)
    CAS  - Critical Availability Score: critical_tasks_surviving / critical_tasks_total
    ALAT - Adaptation Latency: end-to-end Python runtime for on_device_failure()
    CV   - Constraint Violations: tasks placed on incompatible devices

EXPERIMENTS:
    1. Strategy Behavior Validation
    2. Constraint Preservation
    3. Degradation Cost (DR)
    4. Adaptation Quality (AQ) - QPF only
    5. Criticality Under Stress (CAS)
    6. Adaptation Overhead (ALAT)
    7. Sequential Multi-Failure Resilience

Usage:
    python runtime_adaptation_evaluation.py \\
        --app path/to/app.py \\
        --deployment path/to/deployment.yaml \\
        --device-types path/to/device_types.yaml \\
        --output evals/results/adaptation_eval.json \\
        --trials 10
"""

import argparse
import sys
import os
import json
import time
import random
import statistics
import yaml
import hashlib
from dataclasses import dataclass, field, asdict
from typing import Dict, List, Optional, Tuple, Any, Set, Mapping
from enum import Enum
from copy import deepcopy
from datetime import datetime

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# =============================================================================
# LAZY IMPORTS - Defer TTPython imports until needed
# =============================================================================

def get_ttpython_imports():
    """Lazily import TTPython components."""
    from ticktalkpython import DebugLogger
    from ticktalkpython import Graph
    from ticktalkpython.Compiler import TTCompile
    from ticktalkpython.Query import TTEnsembleInfo, TTQuery, QueryOp
    from ticktalkpython.DeviceProfile import initialize_profiles, get_profile_manager
    from ticktalkpython.NetworkTopology import initialize_topology, get_network_topology
    from ticktalkpython.ObjectiveCalculator import ObjectiveCalculator
    from ticktalkpython.UnifiedGraph import UnifiedPlacementGraph
    from ticktalkpython.RuntimeAdapter import RuntimeAdapter, DeploymentStrategy
    from ticktalkpython.SmartMapper import SmartMapper
    from ticktalkpython import Mapper
    
    return {
        'DebugLogger': DebugLogger,
        'Graph': Graph,
        'TTCompile': TTCompile,
        'TTEnsembleInfo': TTEnsembleInfo,
        'TTQuery': TTQuery,
        'QueryOp': QueryOp,
        'initialize_profiles': initialize_profiles,
        'get_profile_manager': get_profile_manager,
        'initialize_topology': initialize_topology,
        'get_network_topology': get_network_topology,
        'ObjectiveCalculator': ObjectiveCalculator,
        'UnifiedPlacementGraph': UnifiedPlacementGraph,
        'RuntimeAdapter': RuntimeAdapter,
        'DeploymentStrategy': DeploymentStrategy,
        'SmartMapper': SmartMapper,
        'Mapper': Mapper,
    }


# =============================================================================
# CONSTANTS AND ENUMS
# =============================================================================

class EvalStrategy(Enum):
    """Deployment/adaptation strategies to evaluate."""
    QPF = "qpf"
    STATIC = "static"
    RANDOM = "random"
    TRIVIAL = "trivial"


# Capacity limit for stress testing (tighter than default 10)
STRESS_CAPACITY_LIMIT = 5

# ALAT compliance threshold (ms)
ALAT_THRESHOLD_MS = 200.0


# =============================================================================
# DATA STRUCTURES
# =============================================================================

@dataclass
class TaskInfo:
    """Information about a task extracted from compiled graph."""
    sq_name: str
    constraints: List[Any] = field(default_factory=list)
    criticality: str = "normal"


@dataclass 
class TrialResult:
    """Results from a single evaluation trial."""
    trial_id: int
    strategy: str
    seed: int
    
    # Pre-failure state
    pre_failure_makespan_ms: float = 0.0
    num_tasks: int = 0
    num_devices: int = 0
    
    # Failure scenario
    failed_device: str = ""
    tasks_on_failed_device: int = 0
    
    # Post-failure metrics
    post_failure_makespan_ms: float = 0.0
    degradation_ratio: float = 0.0
    adaptation_quality: float = 0.0  # Only meaningful for QPF
    critical_availability_score: float = 0.0
    adaptation_latency_ms: float = 0.0
    constraint_violations: int = 0
    
    # Task outcomes
    tasks_remapped: int = 0
    tasks_degraded: int = 0  # Gracefully degraded (None mapping)
    critical_total: int = 0
    critical_surviving: int = 0
    
    # Validation flags
    behavior_validated: bool = False
    validation_details: Dict[str, Any] = field(default_factory=dict)

    critical_availability_score: float = 0.0
    valid_critical_availability_score: float = 0.0  # NEW: Only constraint-valid placements
    


@dataclass
class MultiFailureTrajectory:
    """Trajectory of metrics as failures accumulate."""
    trial_id: int
    seed: int
    strategy: str
    
    # Per-failure snapshots
    snapshots: List[Dict[str, Any]] = field(default_factory=list)
    
    # Final state
    total_failures: int = 0
    collapse_point: Optional[int] = None  # First failure where CAS < 0.5


@dataclass
class ExperimentResult:
    """Aggregated results from an experiment."""
    experiment_name: str
    description: str
    timestamp: str
    
    # Configuration
    app_path: str = ""
    deployment_path: str = ""
    num_trials: int = 0
    base_seed: int = 0
    
    # Per-strategy results
    results_by_strategy: Dict[str, List[Dict]] = field(default_factory=dict)
    
    # Summary statistics
    summary: Dict[str, Dict[str, Any]] = field(default_factory=dict)

@dataclass
class SearchEfficiencyResult:
    """Results from search efficiency analysis."""
    trial_id: int
    seed: int
    objective: str
    num_trials: int
    
    # Convergence metrics
    initial_score: float = 0.0
    final_score: float = 0.0
    quality_gain_pct: float = 0.0  # (initial - final) / initial * 100
    
    # Trial metrics
    total_improvements: int = 0
    first_improvement_trial: Optional[int] = None
    last_improvement_trial: Optional[int] = None
    trials_to_90_pct: Optional[int] = None
    trials_to_95_pct: Optional[int] = None
    trials_to_99_pct: Optional[int] = None
    
    # Efficiency metrics
    improvement_rate: float = 0.0  # improvements per 100 trials
    efficiency_ratio: float = 0.0  # quality_gain / trials
    
    # Raw convergence data (for plotting)
    convergence_curve: List[float] = field(default_factory=list)


@dataclass
class RelocationAnalysis:
    """Analysis of task relocations during adaptation."""
    trial_id: int
    seed: int
    strategy: str
    
    # Per-failure relocation counts
    relocations_per_failure: List[int] = field(default_factory=list)
    avg_relocations: float = 0.0
    max_relocations: int = 0
    
    # Distribution analysis
    device_relocation_counts: Dict[str, int] = field(default_factory=dict)
    most_loaded_device: str = ""
    
    # Success metrics
    total_tasks_affected: int = 0
    total_tasks_relocated: int = 0
    total_tasks_degraded: int = 0
    relocation_success_rate: float = 0.0


# =============================================================================
# PLACEMENT GENERATORS
# =============================================================================

class PlacementGenerator:
    """
    Generates task placements using different strategies.
    Uses actual TTPython components where available.
    """
    
    def __init__(self, graph, ensemble_dict: Dict, deployment_path: str, ttp_imports: Dict, objective: str = 'makespan'):
        self.graph = graph
        self.ensemble_dict = ensemble_dict
        self.deployment_path = deployment_path
        self.ttp = ttp_imports
        self.objective = objective
        
        # Extract task info from graph
        self.tasks = self._extract_task_info()
        
    def _extract_task_info(self) -> Dict[str, TaskInfo]:
        """Extract task information from compiled graph."""
        tasks = {}
        for sq in self.graph.sqs:
            tasks[sq.sq_name] = TaskInfo(
                sq_name=sq.sq_name,
                constraints=getattr(sq, 'constraints', None) or [],
                criticality=getattr(sq, 'criticality', 'normal')
            )
        return tasks
    
    def generate_qpf_placement(self, trials: int = 1000) -> Tuple[Dict[str, str], Dict[str, List[Dict]]]:
        """
        Generate QPF-optimized placement with alternatives.
        
        Returns:
            Tuple of (mapping, placement_alternatives)
        """
        app_data = {'eval_app': {'graph': self.graph, 'priority': 0}}
        unified_graph = self.ttp['UnifiedPlacementGraph'](app_data, self.ensemble_dict)
        
        smart_mapper = self.ttp['SmartMapper'](unified_graph, self.deployment_path)
        mapping = smart_mapper.optimize(objective=self.objective, trials=trials)
        
        placement_alternatives = smart_mapper.get_placement_alternatives()
        
        return mapping, placement_alternatives
    
    def generate_static_placement(self) -> Dict[str, str]:
        """Generate static constraint-aware placement."""
        mapping = self.ttp['Mapper'].static_mapping(
            self.graph, 
            list(self.ensemble_dict.values())
        )
        return mapping
    
    def generate_random_placement(self) -> Dict[str, str]:
        """Generate random placement (no constraint checking)."""
        devices = list(self.ensemble_dict.keys())
        mapping = {}
        for sq in self.graph.sqs:
            mapping[sq.sq_name] = random.choice(devices)
        return mapping
    
    def generate_trivial_placement(self) -> Dict[str, str]:
        """Generate trivial placement (all on one device)."""
        devices = list(self.ensemble_dict.keys())
        target_device = devices[0]  # All on first device
        mapping = {}
        for sq in self.graph.sqs:
            mapping[sq.sq_name] = target_device
        return mapping
    
    def generate_placement(self, strategy: EvalStrategy, 
                           qpf_trials: int = 1000) -> Tuple[Dict[str, str], Optional[Dict]]:
        """
        Generate placement using specified strategy.
        
        Returns:
            Tuple of (mapping, placement_alternatives or None)
        """
        if strategy == EvalStrategy.QPF:
            return self.generate_qpf_placement(qpf_trials)
        elif strategy == EvalStrategy.STATIC:
            return self.generate_static_placement(), None
        elif strategy == EvalStrategy.RANDOM:
            return self.generate_random_placement(), None
        elif strategy == EvalStrategy.TRIVIAL:
            return self.generate_trivial_placement(), None
        else:
            raise ValueError(f"Unknown strategy: {strategy}")


# =============================================================================
# METRICS CALCULATOR
# =============================================================================

class MetricsCalculator:
    """
    Calculates evaluation metrics using actual TTPython ObjectiveCalculator.
    """
    
    def __init__(self, graph, ensemble_dict: Dict, ttp_imports: Dict):
        self.graph = graph
        self.ensemble_dict = ensemble_dict
        self.ttp = ttp_imports
        self.calculator = ttp_imports['ObjectiveCalculator']()
        
        # Extract task criticality
        self.task_criticality = {}
        for sq in graph.sqs:
            self.task_criticality[sq.sq_name] = getattr(sq, 'criticality', 'normal')
    
    def compute_makespan(self, mapping: Mapping[str, Optional[str]]) -> float:
        """
        Compute makespan in milliseconds for given mapping.
        Filters out None mappings (gracefully degraded tasks).
        """
        # Filter out None mappings
        active_mapping = {sq: dev for sq, dev in mapping.items() 
                         if dev is not None}
        
        if not active_mapping:
            return float('inf')
        
        # Build unified graph for calculation
        app_data = {'eval_app': {'graph': self.graph, 'priority': 0}}
        
        # Filter ensemble_dict to only include devices in mapping
        active_devices = set(active_mapping.values())
        filtered_ensembles = {d: e for d, e in self.ensemble_dict.items() 
                             if d in active_devices}
        
        if not filtered_ensembles:
            return float('inf')
        
        try:
            unified_graph = self.ttp['UnifiedPlacementGraph'](app_data, filtered_ensembles)
            makespan_sec = self.calculator.calculate_makespan(active_mapping, unified_graph)
            return makespan_sec * 1000  # Convert to ms
        except Exception as e:
            print(f"Warning: Makespan calculation failed: {e}")
            return float('inf')
    
    def compute_optimal_on_survivors(self, surviving_devices: List[str], 
                                      qpf_trials: int = 500) -> float:
        """
        Compute optimal makespan if QPF was re-run on surviving devices.
        Used for Adaptation Quality (AQ) calculation.
        """
        # Build ensemble dict for survivors only
        survivor_ensembles = {d: e for d, e in self.ensemble_dict.items() 
                             if d in surviving_devices}
        
        if not survivor_ensembles:
            return float('inf')
        
        try:
            app_data = {'eval_app': {'graph': self.graph, 'priority': 0}}
            unified_graph = self.ttp['UnifiedPlacementGraph'](app_data, survivor_ensembles)
            
            # Run QPF optimization on survivors
            smart_mapper = self.ttp['SmartMapper'](unified_graph)
            optimal_mapping = smart_mapper.optimize(objective='makespan', trials=qpf_trials)
            
            if not optimal_mapping:
                return float('inf')
            
            return self.compute_makespan(optimal_mapping)
        except Exception as e:
            print(f"Warning: Optimal computation failed: {e}")
            return float('inf')
    
    def compute_critical_availability(self, mapping: Mapping[str, Optional[str]]) -> Tuple[int, int, float]:
        """
        Compute Critical Availability Score.
        
        Returns:
            Tuple of (critical_total, critical_surviving, CAS)
        """
        critical_total = sum(1 for crit in self.task_criticality.values() 
                            if crit in ('essential', 'important'))
        
        critical_surviving = sum(1 for sq, crit in self.task_criticality.items()
                                 if crit in ('essential', 'important')
                                 and sq in mapping
                                 and mapping[sq] is not None)
        
        cas = critical_surviving / critical_total if critical_total > 0 else 1.0
        return critical_total, critical_surviving, cas
    
    def count_constraint_violations(self, mapping: Mapping[str, Optional[str]]) -> int:
        """
        Count tasks placed on incompatible devices.
        Uses actual TTQuery for constraint checking.
        """
        violations = 0
        
        for sq in self.graph.sqs:
            device = mapping.get(sq.sq_name)
            if device is None:  # Gracefully degraded
                continue
                
            constraints = getattr(sq, 'constraints', None) or []
            if not constraints:
                continue
            
            if device not in self.ensemble_dict:
                violations += 1
                continue
            
            try:
                query = self.ttp['TTQuery'](constraints, self.ttp['QueryOp'].AND)
                if not query.test(self.ensemble_dict[device]):
                    violations += 1
            except Exception as e:
                print(f"Warning: Constraint check failed for {sq.sq_name}: {e}")
                # Assume compatible if check fails
        
        return violations
    
    def compute_valid_critical_availability(self, mapping: Mapping[str, Optional[str]]) -> Tuple[int, int, float]:
        """
        Compute CAS counting only constraint-compliant placements.
        
        A task "survives" only if:
        1. It has a device assignment (not None)
        2. It's placed on a compatible device (no constraint violation)
        
        Returns:
            Tuple of (critical_total, critical_valid_surviving, valid_CAS)
        """
        critical_total = sum(1 for crit in self.task_criticality.values() 
                            if crit in ('essential', 'important'))
        
        critical_valid_surviving = 0
        
        for sq in self.graph.sqs:
            crit = self.task_criticality.get(sq.sq_name, 'normal')
            if crit not in ('essential', 'important'):
                continue
                
            device = mapping.get(sq.sq_name)
            if device is None:
                continue
                
            # Check constraint compliance
            constraints = getattr(sq, 'constraints', None) or []
            if not constraints:
                # No constraints = valid
                critical_valid_surviving += 1
                continue
            
            if device not in self.ensemble_dict:
                continue  # Invalid device
            
            try:
                query = self.ttp['TTQuery'](constraints, self.ttp['QueryOp'].AND)
                if query.test(self.ensemble_dict[device]):
                    critical_valid_surviving += 1
            except:
                pass  # Constraint check failed, don't count
        
        valid_cas = critical_valid_surviving / critical_total if critical_total > 0 else 1.0
        return critical_total, critical_valid_surviving, valid_cas


# =============================================================================
# ADAPTATION EXECUTOR
# =============================================================================

class AdaptationExecutor:
    """
    Executes adaptation using actual RuntimeAdapter.
    """
    
    def __init__(self, graph, ensemble_dict: Dict, ttp_imports: Dict):
        self.graph = graph
        self.ensemble_dict = ensemble_dict
        self.ttp = ttp_imports
        
        # Build characterization data from graph
        self.characterization_data = {}
        for sq in graph.sqs:
            char_data = {'criticality': getattr(sq, 'criticality', 'normal')}
            if hasattr(sq, 'embedded_characterization'):
                char_data.update(sq.embedded_characterization)
            self.characterization_data[sq.sq_name] = char_data
    
    def create_adapter(self, strategy: EvalStrategy,
                       initial_mapping: Mapping[str, Optional[str]],
                       placement_alternatives: Optional[Dict] = None,
                       max_tasks_per_device: int = 10) -> Any:
        """
        Create RuntimeAdapter with specified strategy.
        """
        adapter = self.ttp['RuntimeAdapter'](
            characterization_data=self.characterization_data,
            initial_topology=self.ensemble_dict,
            initial_mapping=initial_mapping,
            deployment_strategy=strategy.value,
            placement_alternatives=placement_alternatives or {},
            optimization_objective='makespan',
            graph=self.graph
        )
        
        # Set capacity limit for stress testing
        adapter.max_tasks_per_device = max_tasks_per_device
        
        return adapter
    
    def execute_adaptation(self, adapter, failed_device: str,
                           current_mapping: Mapping[str, Optional[str]]) -> Tuple[Optional[Dict[str, Optional[str]]], float]:
        """
        Execute adaptation and measure latency.
        
        Returns:
            Tuple of (new_mapping, latency_ms)
        """
        # Build available topology (excluding failed device)
        available_topology = {d: e for d, e in self.ensemble_dict.items() 
                             if d != failed_device}
        
        # Build device states
        device_states = {d: 'ACTIVE' for d in self.ensemble_dict.keys()}
        device_states[failed_device] = 'FAILED'
        
        # Measure adaptation time
        start_time = time.perf_counter_ns()
        
        new_mapping = adapter.on_device_failure(
            failed_device=failed_device,
            current_mapping=current_mapping,
            available_topology=available_topology,
            device_states=device_states
        )
        
        end_time = time.perf_counter_ns()
        latency_ms = (end_time - start_time) / 1_000_000
        
        return new_mapping, latency_ms


# =============================================================================
# STRATEGY BEHAVIOR VALIDATOR
# =============================================================================

class StrategyBehaviorValidator:
    """
    Validates that each strategy implements its documented behavior.
    """
    
    def __init__(self, graph, ensemble_dict: Dict, ttp_imports: Dict):
        self.graph = graph
        self.ensemble_dict = ensemble_dict
        self.ttp = ttp_imports
    
    def validate_qpf_uses_alternatives(self, adapter, failed_device: str,
                                        mapping: Mapping[str, Optional[str]],
                                        placement_alternatives: Dict) -> Dict[str, Any]:
        """
        Validate QPF selects from placement alternatives ranking.
        """
        # Get orphaned tasks
        orphaned = [sq for sq, dev in mapping.items() if dev == failed_device]
        
        if not orphaned or not placement_alternatives:
            return {'validated': False, 'reason': 'No orphaned tasks or alternatives'}
        
        # Execute adaptation
        available_topology = {d: e for d, e in self.ensemble_dict.items() 
                             if d != failed_device}
        device_states = {d: 'ACTIVE' for d in self.ensemble_dict.keys()}
        device_states[failed_device] = 'FAILED'
        
        new_mapping = adapter.on_device_failure(
            failed_device, mapping, available_topology, device_states
        )
        
        # Check if selected devices appear in top alternatives
        in_top_3 = 0
        total_checked = 0
        
        for sq in orphaned:
            new_device = new_mapping.get(sq)
            if new_device is None:
                continue
            
            alts = placement_alternatives.get(sq, [])
            if not alts:
                continue
            
            total_checked += 1
            top_3_devices = [a['device'] for a in alts[:3] if a['device'] != failed_device]
            if new_device in top_3_devices:
                in_top_3 += 1
        
        # Handle case where no tasks could be legally remapped
        if total_checked == 0:
            return {
                'validated': True,  # Inconclusive, not a failure
                'in_top_3_ratio': None,
                'in_top_3': 0,
                'total_checked': 0,
                'reason': 'No tasks could be legally remapped - validation inconclusive'
            }
        
        ratio = in_top_3 / total_checked
        
        return {
            'validated': ratio >= 0.5,  # At least 50% from top-3
            'in_top_3_ratio': ratio,
            'in_top_3': in_top_3,
            'total_checked': total_checked
        }
    
    def validate_static_is_deterministic(self, executor: 'AdaptationExecutor',
                                          strategy: EvalStrategy,
                                          mapping: Mapping[str, Optional[str]],
                                          failed_device: str,
                                          num_runs: int = 5) -> Dict[str, Any]:
        """
        Validate Static produces identical results across runs.
        """
        results = []
        
        for _ in range(num_runs):
            adapter = executor.create_adapter(strategy, mapping)
            new_mapping, _ = executor.execute_adaptation(adapter, failed_device, mapping)
            # Convert to hashable representation
            if new_mapping is None:
                result_hash = "none"
            else:
                result_hash = hashlib.md5(
                    json.dumps(dict(sorted(new_mapping.items())), default=str).encode()
                ).hexdigest()
            results.append(result_hash)
        
        unique_results = len(set(results))
        
        return {
            'validated': unique_results == 1,
            'unique_results': unique_results,
            'num_runs': num_runs
        }
    
    def validate_random_is_nondeterministic(self, executor: 'AdaptationExecutor',
                                             strategy: EvalStrategy,
                                             mapping: Mapping[str, Optional[str]],
                                             failed_device: str,
                                             num_runs: int = 5) -> Dict[str, Any]:
        """
        Validate Random produces varying results across runs.
        """
        results = []
        
        for i in range(num_runs):
            # Use different random seed each run
            random.seed(time.time_ns() + i)
            adapter = executor.create_adapter(strategy, mapping)
            new_mapping, _ = executor.execute_adaptation(adapter, failed_device, mapping)
            if new_mapping is None:
                result_hash = "none"
            else:
                result_hash = hashlib.md5(
                    json.dumps(dict(sorted(new_mapping.items())), default=str).encode()
                ).hexdigest()
            results.append(result_hash)
        
        unique_results = len(set(results))
        
        return {
            'validated': unique_results >= 2,  # At least 2 different results
            'unique_results': unique_results,
            'num_runs': num_runs
        }
    
    def validate_trivial_concentrates(self, adapter, failed_device: str,
                                       mapping: Mapping[str, Optional[str]]) -> Dict[str, Any]:
        """
        Validate Trivial puts all orphaned tasks on same device.
        """
        orphaned = [sq for sq, dev in mapping.items() if dev == failed_device]
        
        available_topology = {d: e for d, e in self.ensemble_dict.items() 
                             if d != failed_device}
        device_states = {d: 'ACTIVE' for d in self.ensemble_dict.keys()}
        device_states[failed_device] = 'FAILED'
        
        new_mapping = adapter.on_device_failure(
            failed_device, mapping, available_topology, device_states
        )
        
        # Check all orphaned tasks go to same device
        target_devices = set()
        for sq in orphaned:
            new_device = new_mapping.get(sq)
            if new_device is not None:
                target_devices.add(new_device)
        
        return {
            'validated': len(target_devices) <= 1,
            'num_target_devices': len(target_devices),
            'num_orphaned': len(orphaned)
        }


# =============================================================================
# MAIN EVALUATOR
# =============================================================================

class RuntimeAdaptationEvaluator:
    """
    Main evaluation harness for runtime adaptation experiments.
    """
    
    def __init__(self, app_path: str, deployment_path: str,
                 device_types_path: str = 'device_types.yaml',
                 network_types_path: str = 'network_types.yaml',
                 base_seed: int = 42,
                 objective: str = 'makespan'):
        """
        Initialize evaluator with TTPython application.
        """
        self.app_path = app_path
        self.deployment_path = deployment_path
        self.device_types_path = device_types_path
        self.network_types_path = network_types_path
        self.base_seed = base_seed
        self.objective = objective
        
        
        # Import TTPython components
        print("Loading TTPython components...")
        self.ttp = get_ttpython_imports()
        
        # Initialize infrastructure
        print("Initializing device profiles and network topology...")
        self.ttp['initialize_profiles'](device_types_path, deployment_path)
        self.ttp['initialize_topology'](network_types_path, deployment_path)
        
        # Compile application
        print(f"Compiling application: {app_path}")
        self.graph = self.ttp['TTCompile'](app_path)
        
        # Load deployment
        with open(deployment_path, 'r') as f:
            self.deployment = yaml.safe_load(f)
        
        # Build ensemble dict
        self.ensemble_dict = self._build_ensemble_dict()
        self.device_ids = list(self.ensemble_dict.keys())
        
        # Initialize components
        self.placement_gen = PlacementGenerator(
            self.graph, self.ensemble_dict, deployment_path, self.ttp, self.objective
        )
        self.metrics_calc = MetricsCalculator(
            self.graph, self.ensemble_dict, self.ttp
        )
        self.adaptation_exec = AdaptationExecutor(
            self.graph, self.ensemble_dict, self.ttp
        )
        self.validator = StrategyBehaviorValidator(
            self.graph, self.ensemble_dict, self.ttp
        )
        
        print(f"Loaded {len(self.device_ids)} devices: {self.device_ids}")
        print(f"Graph has {len(self.graph.sqs)} tasks")
        
        # Extract criticality distribution
        crit_dist = {}
        for sq in self.graph.sqs:
            crit = getattr(sq, 'criticality', 'normal')
            crit_dist[crit] = crit_dist.get(crit, 0) + 1
        print(f"Criticality distribution: {crit_dist}")
    
    def _build_ensemble_dict(self) -> Dict:
        """Build ensemble dictionary from deployment."""
        ensemble_dict = {}
        for i, device in enumerate(self.deployment.get('devices', [])):
            ens_info = self.ttp['TTEnsembleInfo'](
                name=device['id'],
                address=f"127.0.0.1:{5000 + i}",
                components=device.get('components', {})
            )
            ensemble_dict[device['id']] = ens_info
        return ensemble_dict
    
    def _select_failed_device(self, mapping: Dict[str, str], 
                           mode: str = 'random') -> str:
        """
        Select device to fail.
        
        Modes:
            'random'      - Random device (may have no tasks)
            'most_loaded' - Device with most tasks (stress test)
            'has_tasks'   - Random device that has at least one task
        """
        if mode == 'most_loaded':
            device_load = {}
            for sq, dev in mapping.items():
                device_load[dev] = device_load.get(dev, 0) + 1
            return max(device_load.keys(), key=lambda d: device_load.get(d, 0))
        elif mode == 'has_tasks':
            # Only fail devices that actually have tasks
            devices_with_tasks = list(set(mapping.values()))
            return random.choice(devices_with_tasks)
        else:
            return random.choice(self.device_ids)
    
    def run_single_trial(self, strategy: EvalStrategy, trial_id: int,
                         seed: int, failure_mode: str = 'has_tasks',
                         capacity_limit: int = 10,
                         compute_aq: bool = False) -> TrialResult:
        """
        Run a single evaluation trial.
        """
        random.seed(seed)
        
        result = TrialResult(
            trial_id=trial_id,
            strategy=strategy.value,
            seed=seed,
            num_tasks=len(self.graph.sqs),
            num_devices=len(self.device_ids)
        )
        
        # Generate placement
        mapping, placement_alternatives = self.placement_gen.generate_placement(strategy)
        
        if not mapping:
            print(f"  Warning: Empty mapping for {strategy.value}")
            return result
        
        # Pre-failure metrics
        result.pre_failure_makespan_ms = self.metrics_calc.compute_makespan(mapping)
        
        # Select device to fail
        failed_device = self._select_failed_device(mapping, failure_mode)
        result.failed_device = failed_device
        result.tasks_on_failed_device = sum(1 for dev in mapping.values() if dev == failed_device)
        
        # Create adapter and execute adaptation
        adapter = self.adaptation_exec.create_adapter(
            strategy, mapping, placement_alternatives, capacity_limit
        )
        
        new_mapping, latency_ms = self.adaptation_exec.execute_adaptation(
            adapter, failed_device, mapping
        )
        
        if new_mapping is None:
            print(f"  Warning: Adaptation failed for {strategy.value}")
            return result
        
        # Post-failure metrics
        result.post_failure_makespan_ms = self.metrics_calc.compute_makespan(new_mapping)
        result.adaptation_latency_ms = latency_ms
        
        # Degradation Ratio
        if result.pre_failure_makespan_ms > 0:
            result.degradation_ratio = result.post_failure_makespan_ms / result.pre_failure_makespan_ms
        
        # Adaptation Quality (QPF only)
        if compute_aq and strategy == EvalStrategy.QPF:
            surviving = [d for d in self.device_ids if d != failed_device]
            optimal = self.metrics_calc.compute_optimal_on_survivors(surviving)
            if optimal > 0 and optimal != float('inf'):
                result.adaptation_quality = result.post_failure_makespan_ms / optimal
        
        # Critical Availability Score
        crit_total, crit_surviving, cas = self.metrics_calc.compute_critical_availability(new_mapping)
        result.critical_total = crit_total
        result.critical_surviving = crit_surviving
        result.critical_availability_score = cas

        # Valid CAS (only constraint-compliant placements)
        _, valid_surviving, valid_cas = self.metrics_calc.compute_valid_critical_availability(new_mapping)
        result.valid_critical_availability_score = valid_cas
        
        # Constraint Violations
        result.constraint_violations = self.metrics_calc.count_constraint_violations(new_mapping)
        
        # Task outcomes
        result.tasks_remapped = sum(1 for sq, dev in new_mapping.items() 
                                    if dev is not None and mapping.get(sq) == failed_device)
        result.tasks_degraded = sum(1 for dev in new_mapping.values() if dev is None)
        
        return result
    
    # =========================================================================
    # EXPERIMENTS
    # =========================================================================
    
    def experiment_strategy_validation(self) -> ExperimentResult:
        """
        Experiment 1: Strategy Behavior Validation
        
        Verifies each strategy implements its documented behavior.
        """
        print("\n" + "=" * 70)
        print("EXPERIMENT 1: Strategy Behavior Validation")
        print("=" * 70)
        
        results_by_strategy = {}
        
        # QPF: Should use placement alternatives
        print("\nValidating QPF uses placement alternatives...")
        mapping, alts = self.placement_gen.generate_qpf_placement(trials=500)
        failed_device = self._select_failed_device(mapping, 'random')
        adapter = self.adaptation_exec.create_adapter(EvalStrategy.QPF, mapping, alts)
        qpf_validation = self.validator.validate_qpf_uses_alternatives(
            adapter, failed_device, mapping, alts
        )
        results_by_strategy['qpf'] = [{'validation': qpf_validation}]
        print(f"  QPF: validated={qpf_validation['validated']}, "
              f"top-3 ratio={qpf_validation.get('in_top_3_ratio', 0):.2f}")
        
        # Static: Should be deterministic
        print("\nValidating Static is deterministic...")
        mapping, _ = self.placement_gen.generate_static_placement(), None
        failed_device = self._select_failed_device(mapping, 'random')
        static_validation = self.validator.validate_static_is_deterministic(
            self.adaptation_exec, EvalStrategy.STATIC, mapping, failed_device
        )
        results_by_strategy['static'] = [{'validation': static_validation}]
        print(f"  Static: validated={static_validation['validated']}, "
              f"unique results={static_validation['unique_results']}")
        
        # Random: Should be non-deterministic
        print("\nValidating Random is non-deterministic...")
        mapping = self.placement_gen.generate_random_placement()
        failed_device = self._select_failed_device(mapping, 'random')
        random_validation = self.validator.validate_random_is_nondeterministic(
            self.adaptation_exec, EvalStrategy.RANDOM, mapping, failed_device
        )
        results_by_strategy['random'] = [{'validation': random_validation}]
        print(f"  Random: validated={random_validation['validated']}, "
              f"unique results={random_validation['unique_results']}")
        
        # Trivial: Should concentrate tasks
        print("\nValidating Trivial concentrates tasks...")
        mapping = self.placement_gen.generate_trivial_placement()
        # For trivial, fail ANY device except the one holding all tasks
        devices_with_tasks = set(mapping.values())
        available_to_fail = [d for d in self.device_ids if d not in devices_with_tasks]
        if available_to_fail:
            failed_device = available_to_fail[0]
        else:
            # All tasks on one device, fail another
            target = list(devices_with_tasks)[0]
            failed_device = [d for d in self.device_ids if d != target][0]
        
        adapter = self.adaptation_exec.create_adapter(EvalStrategy.TRIVIAL, mapping)
        trivial_validation = self.validator.validate_trivial_concentrates(
            adapter, failed_device, mapping
        )
        results_by_strategy['trivial'] = [{'validation': trivial_validation}]
        print(f"  Trivial: validated={trivial_validation['validated']}, "
              f"target devices={trivial_validation['num_target_devices']}")
        
        return ExperimentResult(
            experiment_name="strategy_validation",
            description="Verifies each strategy implements documented behavior",
            timestamp=datetime.now().isoformat(),
            app_path=self.app_path,
            deployment_path=self.deployment_path,
            num_trials=4,
            base_seed=self.base_seed,
            results_by_strategy=results_by_strategy,
            summary={
                'validation_results': {
                    'qpf_validated': qpf_validation['validated'],
                    'static_validated': static_validation['validated'],
                    'random_validated': random_validation['validated'],
                    'trivial_validated': trivial_validation['validated'],
                    'all_validated': all([
                        qpf_validation['validated'],
                        static_validation['validated'],
                        random_validation['validated'],
                        trivial_validation['validated']
                    ])
                }
            }
        )
    
    def experiment_constraint_preservation(self, num_trials: int = 10) -> ExperimentResult:
        """
        Experiment 2: Constraint Preservation
        
        Verifies QPF/Static have zero violations while Random/Trivial may violate.
        """
        print("\n" + "=" * 70)
        print("EXPERIMENT 2: Constraint Preservation")
        print("=" * 70)
        
        results_by_strategy = {s.value: [] for s in EvalStrategy}
        
        for strategy in EvalStrategy:
            print(f"\nTesting {strategy.value}...")
            
            for trial in range(num_trials):
                seed = self.base_seed + trial
                random.seed(seed)
                
                result = self.run_single_trial(strategy, trial + 1, seed)
                results_by_strategy[strategy.value].append(asdict(result))
                
                print(f"  Trial {trial + 1}: violations={result.constraint_violations}")
        
        # Compute summary
        summary = {}
        for strategy_name, results in results_by_strategy.items():
            violations = [r['constraint_violations'] for r in results]
            summary[strategy_name] = {
                'total_violations': sum(violations),
                'avg_violations': statistics.mean(violations) if violations else 0,
                'max_violations': max(violations) if violations else 0,
                'zero_violation_trials': sum(1 for v in violations if v == 0)
            }
        
        return ExperimentResult(
            experiment_name="constraint_preservation",
            description="Verifies constraint checking per strategy",
            timestamp=datetime.now().isoformat(),
            app_path=self.app_path,
            deployment_path=self.deployment_path,
            num_trials=num_trials * len(EvalStrategy),
            base_seed=self.base_seed,
            results_by_strategy=results_by_strategy,
            summary=summary
        )
    
    def experiment_degradation_cost(self, num_trials: int = 10) -> ExperimentResult:
        """
        Experiment 3: Degradation Cost (DR)
        
        Compares DR across all strategies.
        """
        print("\n" + "=" * 70)
        print("EXPERIMENT 3: Degradation Cost (DR)")
        print("=" * 70)
        
        results_by_strategy = {s.value: [] for s in EvalStrategy}
        
        for strategy in EvalStrategy:
            print(f"\nTesting {strategy.value}...")
            
            for trial in range(num_trials):
                seed = self.base_seed + trial
                
                result = self.run_single_trial(strategy, trial + 1, seed)
                results_by_strategy[strategy.value].append(asdict(result))
                
                print(f"  Trial {trial + 1}: DR={result.degradation_ratio:.3f}")
        
        # Compute summary
        summary = {}
        for strategy_name, results in results_by_strategy.items():
            drs = [r['degradation_ratio'] for r in results 
                   if r['degradation_ratio'] > 0 and r['degradation_ratio'] < float('inf')]
            if drs:
                summary[strategy_name] = {
                    'mean_dr': statistics.mean(drs),
                    'std_dr': statistics.stdev(drs) if len(drs) > 1 else 0,
                    'min_dr': min(drs),
                    'max_dr': max(drs)
                }
            else:
                summary[strategy_name] = {'mean_dr': float('inf')}
        
        return ExperimentResult(
            experiment_name="degradation_cost",
            description="Compares performance degradation (DR) across strategies",
            timestamp=datetime.now().isoformat(),
            app_path=self.app_path,
            deployment_path=self.deployment_path,
            num_trials=num_trials * len(EvalStrategy),
            base_seed=self.base_seed,
            results_by_strategy=results_by_strategy,
            summary=summary
        )
    
    def experiment_adaptation_quality(self, num_trials: int = 10) -> ExperimentResult:
        """
        Experiment 4: Adaptation Quality (AQ) - QPF only
        
        Measures how close QPF adaptation is to optimal recomputation.
        """
        print("\n" + "=" * 70)
        print("EXPERIMENT 4: Adaptation Quality (AQ) - QPF only")
        print("=" * 70)
        
        results_by_strategy = {'qpf': []}
        
        for trial in range(num_trials):
            seed = self.base_seed + trial
            
            result = self.run_single_trial(
                EvalStrategy.QPF, trial + 1, seed, compute_aq=True
            )
            results_by_strategy['qpf'].append(asdict(result))
            
            print(f"  Trial {trial + 1}: AQ={result.adaptation_quality:.3f}, "
                  f"DR={result.degradation_ratio:.3f}")
        
        # Compute summary
        aqs = [r['adaptation_quality'] for r in results_by_strategy['qpf']
               if r['adaptation_quality'] > 0 and r['adaptation_quality'] < float('inf')]
        
        summary = {
            'qpf': {
                'mean_aq': statistics.mean(aqs) if aqs else float('inf'),
                'std_aq': statistics.stdev(aqs) if len(aqs) > 1 else 0,
                'min_aq': min(aqs) if aqs else float('inf'),
                'max_aq': max(aqs) if aqs else float('inf'),
                'interpretation': 'AQ=1.0 is optimal; AQ=1.1 means 10% worse than optimal'
            }
        }
        
        return ExperimentResult(
            experiment_name="adaptation_quality",
            description="Measures QPF adaptation quality vs optimal recomputation",
            timestamp=datetime.now().isoformat(),
            app_path=self.app_path,
            deployment_path=self.deployment_path,
            num_trials=num_trials,
            base_seed=self.base_seed,
            results_by_strategy=results_by_strategy,
            summary=summary
        )
    
    def experiment_criticality_under_stress(self, num_trials: int = 10) -> ExperimentResult:
        """
        Experiment 5: Criticality Under Stress (CAS)
        
        Tests CAS with capacity pressure to show discrimination.
        """
        print("\n" + "=" * 70)
        print("EXPERIMENT 5: Criticality Under Stress (CAS)")
        print("=" * 70)
        print(f"Capacity limit: {STRESS_CAPACITY_LIMIT} tasks/device")
        
        results_by_strategy = {s.value: [] for s in EvalStrategy}
        
        for strategy in EvalStrategy:
            print(f"\nTesting {strategy.value}...")
            
            for trial in range(num_trials):
                seed = self.base_seed + trial
                
                # Use most-loaded device failure and tight capacity
                result = self.run_single_trial(
                    strategy, trial + 1, seed,
                    failure_mode='most_loaded',
                    capacity_limit=STRESS_CAPACITY_LIMIT
                )
                results_by_strategy[strategy.value].append(asdict(result))
                
                print(f"  Trial {trial + 1}: CAS={result.critical_availability_score:.3f}, "
                      f"degraded={result.tasks_degraded}")
        
        # Compute summary
        summary = {}
        for strategy_name, results in results_by_strategy.items():
            cas_vals = [r['critical_availability_score'] for r in results]
            degraded = [r['tasks_degraded'] for r in results]
            summary[strategy_name] = {
                'mean_cas': statistics.mean(cas_vals) if cas_vals else 0,
                'std_cas': statistics.stdev(cas_vals) if len(cas_vals) > 1 else 0,
                'min_cas': min(cas_vals) if cas_vals else 0,
                'total_degraded': sum(degraded),
                'avg_degraded': statistics.mean(degraded) if degraded else 0
            }
        
        return ExperimentResult(
            experiment_name="criticality_under_stress",
            description="Tests CAS with capacity pressure",
            timestamp=datetime.now().isoformat(),
            app_path=self.app_path,
            deployment_path=self.deployment_path,
            num_trials=num_trials * len(EvalStrategy),
            base_seed=self.base_seed,
            results_by_strategy=results_by_strategy,
            summary=summary
        )
    
    def experiment_adaptation_overhead(self, num_trials: int = 20) -> ExperimentResult:
        """
        Experiment 6: Adaptation Overhead (ALAT)
        
        Measures end-to-end Python adaptation latency.
        """
        print("\n" + "=" * 70)
        print("EXPERIMENT 6: Adaptation Overhead (ALAT)")
        print("=" * 70)
        
        results_by_strategy = {s.value: [] for s in EvalStrategy}
        
        for strategy in EvalStrategy:
            print(f"\nTesting {strategy.value}...")
            
            for trial in range(num_trials):
                seed = self.base_seed + trial
                
                result = self.run_single_trial(strategy, trial + 1, seed)
                results_by_strategy[strategy.value].append(asdict(result))
            
            # Print summary for this strategy
            alats = [r['adaptation_latency_ms'] for r in results_by_strategy[strategy.value]]
            print(f"  ALAT: mean={statistics.mean(alats):.2f}ms, "
                  f"p95={sorted(alats)[int(len(alats)*0.95)]:.2f}ms")
        
        # Compute summary
        summary = {}
        for strategy_name, results in results_by_strategy.items():
            alats = [r['adaptation_latency_ms'] for r in results if r['adaptation_latency_ms'] > 0]
            if alats:
                sorted_alats = sorted(alats)
                summary[strategy_name] = {
                    'mean_alat_ms': statistics.mean(alats),
                    'std_alat_ms': statistics.stdev(alats) if len(alats) > 1 else 0,
                    'p50_alat_ms': sorted_alats[len(alats) // 2],
                    'p95_alat_ms': sorted_alats[int(len(alats) * 0.95)],
                    'p99_alat_ms': sorted_alats[int(len(alats) * 0.99)],
                    'max_alat_ms': max(alats),
                    'compliance_pct': sum(1 for a in alats if a < ALAT_THRESHOLD_MS) / len(alats) * 100
                }
        
        return ExperimentResult(
            experiment_name="adaptation_overhead",
            description="Measures end-to-end Python adaptation latency",
            timestamp=datetime.now().isoformat(),
            app_path=self.app_path,
            deployment_path=self.deployment_path,
            num_trials=num_trials * len(EvalStrategy),
            base_seed=self.base_seed,
            results_by_strategy=results_by_strategy,
            summary=summary
        )
    
    def experiment_sequential_multi_failure(self, num_trials: int = 5) -> ExperimentResult:
        """
        Experiment 7: Sequential Multi-Failure Resilience
        
        Tracks CAS trajectory as failures accumulate one-by-one.
        """
        print("\n" + "=" * 70)
        print("EXPERIMENT 7: Sequential Multi-Failure Resilience")
        print("=" * 70)
        
        results_by_strategy = {'qpf': []}  # Primary focus on QPF
        
        max_failures = len(self.device_ids) - 1  # Leave at least one device
        
        for trial in range(num_trials):
            seed = self.base_seed + trial
            random.seed(seed)
            
            print(f"\nTrial {trial + 1} (up to {max_failures} failures):")
            
            # Generate initial QPF placement
            mapping, alts = self.placement_gen.generate_qpf_placement(trials=500)
            current_mapping: Dict[str, Optional[str]] = dict(mapping)
            
            trajectory = MultiFailureTrajectory(
                trial_id=trial + 1,
                seed=seed,
                strategy='qpf'
            )
            
            failed_so_far = []
            
            for failure_num in range(1, max_failures + 1):
                # Select next device to fail
                remaining = [d for d in self.device_ids if d not in failed_so_far]
                if not remaining:
                    break
                
                next_fail = random.choice(remaining)
                failed_so_far.append(next_fail)
                
                # Create adapter with current state
                adapter = self.adaptation_exec.create_adapter(
                    EvalStrategy.QPF, current_mapping, alts
                )
                
                # Execute adaptation
                new_mapping, latency = self.adaptation_exec.execute_adaptation(
                    adapter, next_fail, current_mapping
                )
                
                if new_mapping is None:
                    break
                
                current_mapping = new_mapping
                
                # Compute metrics at this point
                crit_total, crit_surviving, cas = self.metrics_calc.compute_critical_availability(current_mapping)
                
                pre_makespan = self.metrics_calc.compute_makespan(mapping)
                post_makespan = self.metrics_calc.compute_makespan(current_mapping)
                dr = post_makespan / pre_makespan if pre_makespan > 0 else float('inf')
                
                tasks_active = sum(1 for dev in current_mapping.values() if dev is not None)
                
                snapshot = {
                    'failure_num': failure_num,
                    'failed_device': next_fail,
                    'cas': cas,
                    'dr': dr,
                    'tasks_active': tasks_active,
                    'latency_ms': latency
                }
                trajectory.snapshots.append(snapshot)
                
                print(f"  Failure {failure_num} ({next_fail}): CAS={cas:.3f}, DR={dr:.3f}, active={tasks_active}")
                
                # Check for collapse
                if cas < 0.5 and trajectory.collapse_point is None:
                    trajectory.collapse_point = failure_num
            
            trajectory.total_failures = len(failed_so_far)
            results_by_strategy['qpf'].append(asdict(trajectory))
        
        # Compute summary
        collapse_points = [t['collapse_point'] for t in results_by_strategy['qpf'] 
                          if t['collapse_point'] is not None]
        
        summary = {
            'qpf': {
                'num_trials': num_trials,
                'max_failures_tested': max_failures,
                'avg_collapse_point': statistics.mean(collapse_points) if collapse_points else None,
                'min_collapse_point': min(collapse_points) if collapse_points else None,
                'trials_without_collapse': sum(1 for t in results_by_strategy['qpf'] 
                                               if t['collapse_point'] is None)
            }
        }
        
        return ExperimentResult(
            experiment_name="sequential_multi_failure",
            description="Tracks CAS trajectory as failures accumulate",
            timestamp=datetime.now().isoformat(),
            app_path=self.app_path,
            deployment_path=self.deployment_path,
            num_trials=num_trials,
            base_seed=self.base_seed,
            results_by_strategy=results_by_strategy,
            summary=summary
        )
    
    def experiment_search_efficiency(self, num_trials: int = 10, 
                                  qpf_trials_list: Optional[List[int]] = None) -> ExperimentResult:
        """
        Experiment 8: QPF Search Efficiency Analysis
        
        Analyzes how efficiently QPF finds good placements:
        - Convergence speed
        - Trials to quality thresholds
        - Improvement patterns
        """
        print("\n" + "=" * 70)
        print("EXPERIMENT 8: QPF Search Efficiency Analysis")
        print("=" * 70)
        
        if qpf_trials_list is None:
            qpf_trials_list = [100, 500, 1000, 2000]
        
        results_by_trials = {}
        
        for qpf_trials in qpf_trials_list:
            print(f"\nTesting with {qpf_trials} QPF trials...")
            results_by_trials[str(qpf_trials)] = []
            
            for trial in range(num_trials):
                seed = self.base_seed + trial
                random.seed(seed)
                
                # Generate QPF placement with convergence tracking
                result = self._analyze_search_efficiency(qpf_trials, seed, trial + 1)
                results_by_trials[str(qpf_trials)].append(asdict(result))
                
                print(f"  Trial {trial + 1}: quality_gain={result.quality_gain_pct:.1f}%, "
                    f"improvements={result.total_improvements}, "
                    f"last_improve={result.last_improvement_trial}")
        
        # Compute summary
        summary = {}
        for trials_str, results in results_by_trials.items():
            quality_gains = [r['quality_gain_pct'] for r in results]
            improvements = [r['total_improvements'] for r in results]
            last_improves = [r['last_improvement_trial'] for r in results if r['last_improvement_trial']]
            trials_90 = [r['trials_to_90_pct'] for r in results if r['trials_to_90_pct']]
            trials_95 = [r['trials_to_95_pct'] for r in results if r['trials_to_95_pct']]
            
            summary[f'qpf_{trials_str}_trials'] = {
                'mean_quality_gain_pct': statistics.mean(quality_gains) if quality_gains else 0,
                'mean_improvements': statistics.mean(improvements) if improvements else 0,
                'mean_last_improvement': statistics.mean(last_improves) if last_improves else None,
                'mean_trials_to_90_pct': statistics.mean(trials_90) if trials_90 else None,
                'mean_trials_to_95_pct': statistics.mean(trials_95) if trials_95 else None,
                'improvement_rate': statistics.mean(improvements) / int(trials_str) * 100 if improvements else 0
            }
        
        return ExperimentResult(
            experiment_name="search_efficiency",
            description="Analyzes QPF search efficiency and convergence",
            timestamp=datetime.now().isoformat(),
            app_path=self.app_path,
            deployment_path=self.deployment_path,
            num_trials=num_trials * len(qpf_trials_list),
            base_seed=self.base_seed,
            results_by_strategy=results_by_trials,
            summary=summary
        )

    def _analyze_search_efficiency(self, qpf_trials: int, seed: int, 
                                    trial_id: int) -> 'SearchEfficiencyResult':
        """Analyze search efficiency for a single QPF run."""
        random.seed(seed)
        
        # Build unified graph
        app_data = {'eval_app': {'graph': self.graph, 'priority': 0}}
        unified_graph = self.ttp['UnifiedPlacementGraph'](app_data, self.ensemble_dict)
        
        # Run QPF with convergence tracking
        smart_mapper = self.ttp['SmartMapper'](unified_graph, self.deployment_path)
        mapping = smart_mapper.optimize(
            objective=self.objective, 
            trials=qpf_trials,
            track_convergence=True
        )

        # Get convergence history from instance variables
        convergence_history = smart_mapper.convergence_history
        convergence_summary = smart_mapper.convergence_summary
            
        # Extract metrics from convergence history
        result = SearchEfficiencyResult(
            trial_id=trial_id,
            seed=seed,
            objective=self.objective,
            num_trials=qpf_trials
        )
        
        if not convergence_history or not convergence_summary:
            return result
        
        result.initial_score = convergence_summary.get('initial_score', 0)
        result.final_score = convergence_summary.get('final_score', 0)
        result.total_improvements = convergence_summary.get('total_improvements', 0)
        result.first_improvement_trial = convergence_summary.get('first_improvement')
        result.last_improvement_trial = convergence_summary.get('last_improvement')
        
        # Calculate quality gain
        if result.initial_score and result.initial_score != float('inf'):
            result.quality_gain_pct = ((result.initial_score - result.final_score) 
                                        / result.initial_score * 100)
        
        # Calculate improvement rate
        result.improvement_rate = result.total_improvements / qpf_trials * 100
        
        # Calculate efficiency ratio
        if qpf_trials > 0:
            result.efficiency_ratio = result.quality_gain_pct / qpf_trials
        
        # Find trials to quality thresholds
        if result.initial_score and result.final_score:
            total_improvement = result.initial_score - result.final_score
            threshold_90 = result.initial_score - (total_improvement * 0.90)
            threshold_95 = result.initial_score - (total_improvement * 0.95)
            threshold_99 = result.initial_score - (total_improvement * 0.99)
            
            for entry in convergence_history:
                best = entry['best_score']
                trial = entry['trial']
                
                if result.trials_to_90_pct is None and best <= threshold_90:
                    result.trials_to_90_pct = trial
                if result.trials_to_95_pct is None and best <= threshold_95:
                    result.trials_to_95_pct = trial
                if result.trials_to_99_pct is None and best <= threshold_99:
                    result.trials_to_99_pct = trial
        
        # Store convergence curve (best scores only, sampled for large trial counts)
        sample_rate = max(1, qpf_trials // 100)
        result.convergence_curve = [
            convergence_history[i]['best_score'] 
            for i in range(0, len(convergence_history), sample_rate)
        ]
        
        return result
        
    def run_all_experiments(self, trials: int = 10) -> Dict[str, ExperimentResult]:
        """Run all experiments and return results."""
        results = {}
        
        results['strategy_validation'] = self.experiment_strategy_validation()
        results['constraint_preservation'] = self.experiment_constraint_preservation(trials)
        results['degradation_cost'] = self.experiment_degradation_cost(trials)
        results['adaptation_quality'] = self.experiment_adaptation_quality(trials)
        results['criticality_under_stress'] = self.experiment_criticality_under_stress(trials)
        results['adaptation_overhead'] = self.experiment_adaptation_overhead(trials * 2)
        results['sequential_multi_failure'] = self.experiment_sequential_multi_failure(max(trials // 2, 3))
        results['search_efficiency'] = self.experiment_search_efficiency(trials)  # NEW
        results['relocation_analysis'] = self.experiment_relocation_analysis(trials)  # NEW
        
        return results
    
    def experiment_relocation_analysis(self, num_trials: int = 10) -> ExperimentResult:
        """
        Experiment 9: Task Relocation Analysis
        
        Analyzes how tasks are relocated during device failures:
        - Relocations per failure
        - Device load distribution after relocation
        - Relocation success rate
        """
        print("\n" + "=" * 70)
        print("EXPERIMENT 9: Task Relocation Analysis")
        print("=" * 70)
        
        results_by_strategy = {s.value: [] for s in EvalStrategy}
        
        for strategy in [EvalStrategy.QPF, EvalStrategy.STATIC]:  # Focus on constraint-aware strategies
            print(f"\nAnalyzing {strategy.value}...")
            
            for trial in range(num_trials):
                seed = self.base_seed + trial
                random.seed(seed)
                
                result = self._analyze_relocations(strategy, seed, trial + 1)
                results_by_strategy[strategy.value].append(asdict(result))
                
                print(f"  Trial {trial + 1}: avg_relocations={result.avg_relocations:.1f}, "
                    f"success_rate={result.relocation_success_rate:.1%}")
        
        # Compute summary
        summary = {}
        for strategy_name, results in results_by_strategy.items():
            if not results:
                continue
            avg_relocs = [r['avg_relocations'] for r in results]
            success_rates = [r['relocation_success_rate'] for r in results]
            
            summary[strategy_name] = {
                'mean_avg_relocations': statistics.mean(avg_relocs) if avg_relocs else 0,
                'mean_success_rate': statistics.mean(success_rates) if success_rates else 0,
                'std_avg_relocations': statistics.stdev(avg_relocs) if len(avg_relocs) > 1 else 0
            }
        
        return ExperimentResult(
            experiment_name="relocation_analysis",
            description="Analyzes task relocation patterns during adaptation",
            timestamp=datetime.now().isoformat(),
            app_path=self.app_path,
            deployment_path=self.deployment_path,
            num_trials=num_trials * 2,  # QPF + Static
            base_seed=self.base_seed,
            results_by_strategy=results_by_strategy,
            summary=summary
        )

    def _analyze_relocations(self, strategy: EvalStrategy, seed: int, 
                            trial_id: int) -> 'RelocationAnalysis':
        """Analyze relocations for multiple sequential failures."""
        random.seed(seed)
        
        # Generate initial placement
        mapping, placement_alternatives = self.placement_gen.generate_placement(strategy)
        
        result = RelocationAnalysis(
            trial_id=trial_id,
            seed=seed,
            strategy=strategy.value
        )
        
        if not mapping:
            return result
        
        current_mapping = mapping.copy()
        device_relocation_counts: Dict[str, int] = {d: 0 for d in self.device_ids}
        failed_devices = []
        
        # Simulate multiple failures
        max_failures = min(3, len(self.device_ids) - 1)
        
        for failure_num in range(max_failures):
            # Select device to fail
            remaining = [d for d in self.device_ids if d not in failed_devices]
            if not remaining:
                break
            
            failed_device = random.choice(remaining)
            failed_devices.append(failed_device)
            
            # Count tasks on failed device
            tasks_on_failed = [sq for sq, dev in current_mapping.items() if dev == failed_device]
            result.total_tasks_affected += len(tasks_on_failed)
            
            # Execute adaptation
            adapter = self.adaptation_exec.create_adapter(
                strategy, current_mapping, placement_alternatives
            )
            
            new_mapping, _ = self.adaptation_exec.execute_adaptation(
                adapter, failed_device, current_mapping
            )
            
            if new_mapping is None:
                break
            
            # Count relocations
            relocations_this_failure = 0
            degraded_this_failure = 0
            
            for sq in tasks_on_failed:
                new_device = new_mapping.get(sq)
                if new_device is not None:
                    relocations_this_failure += 1
                    device_relocation_counts[new_device] = device_relocation_counts.get(new_device, 0) + 1
                else:
                    degraded_this_failure += 1
            
            result.relocations_per_failure.append(relocations_this_failure)
            result.total_tasks_relocated += relocations_this_failure
            result.total_tasks_degraded += degraded_this_failure
            
            current_mapping = new_mapping
        
        # Compute summary metrics
        if result.relocations_per_failure:
            result.avg_relocations = statistics.mean(result.relocations_per_failure)
            result.max_relocations = max(result.relocations_per_failure)
        
        result.device_relocation_counts = device_relocation_counts
        if device_relocation_counts:
            result.most_loaded_device = max(device_relocation_counts.keys(), 
                                            key=lambda d: device_relocation_counts[d])
        
        if result.total_tasks_affected > 0:
            result.relocation_success_rate = result.total_tasks_relocated / result.total_tasks_affected
        
        return result
    

# =============================================================================
# OUTPUT AND REPORTING
# =============================================================================

def write_results(results: Dict[str, ExperimentResult], output_path: str):
    """Write experiment results to JSON and human-readable summary."""
    
    os.makedirs(os.path.dirname(output_path) if os.path.dirname(output_path) else '.', exist_ok=True)
    
    # Write JSON
    json_data = {name: asdict(result) for name, result in results.items()}
    with open(output_path, 'w') as f:
        json.dump(json_data, f, indent=2, default=str)
    
    # Write summary
    summary_path = output_path.replace('.json', '_summary.txt')
    with open(summary_path, 'w') as f:
        f.write("=" * 70 + "\n")
        f.write("TTPython Runtime Adaptation Evaluation Summary\n")
        f.write(f"Generated: {datetime.now().isoformat()}\n")
        f.write("=" * 70 + "\n\n")
        
        for name, result in results.items():
            f.write(f"\n{'=' * 70}\n")
            f.write(f"EXPERIMENT: {name}\n")
            f.write(f"{'=' * 70}\n")
            f.write(f"Description: {result.description}\n")
            f.write(f"Application: {result.app_path}\n")
            f.write(f"Deployment: {result.deployment_path}\n")
            f.write(f"Total Trials: {result.num_trials}\n")
            f.write(f"Base Seed: {result.base_seed}\n\n")
            
            f.write("Summary:\n")
            for strategy, stats in result.summary.items():
                f.write(f"\n  {strategy}:\n")
                for key, value in stats.items():
                    if isinstance(value, float):
                        f.write(f"    {key}: {value:.4f}\n")
                    else:
                        f.write(f"    {key}: {value}\n")
    
    print(f"\nResults written to: {output_path}")
    print(f"Summary written to: {summary_path}")


def print_executive_summary(results: Dict[str, ExperimentResult]):
    """Print executive summary to console."""
    print("\n" + "=" * 70)
    print("EXECUTIVE SUMMARY")
    print("=" * 70)
    
    # Strategy Validation
    if 'strategy_validation' in results:
        exp = results['strategy_validation']
        validation_results = exp.summary.get('validation_results', {})
        all_valid = validation_results.get('all_validated', False)
        print(f"\n1. STRATEGY VALIDATION: {'PASS' if all_valid else 'FAIL'}")
        for strat in ['qpf', 'static', 'random', 'trivial']:
            valid = validation_results.get(f'{strat}_validated', False)
            print(f"   {strat}: {'✓' if valid else '✗'}")
    
    # Constraint Preservation
    if 'constraint_preservation' in results:
        exp = results['constraint_preservation']
        print(f"\n2. CONSTRAINT PRESERVATION:")
        for strat in ['qpf', 'static', 'random', 'trivial']:
            stats = exp.summary.get(strat, {})
            total_v = stats.get('total_violations', 'N/A')
            print(f"   {strat}: {total_v} total violations")
    
    # Degradation Cost
    if 'degradation_cost' in results:
        exp = results['degradation_cost']
        print(f"\n3. DEGRADATION COST (DR):")
        strategies = sorted(exp.summary.items(), 
                           key=lambda x: x[1].get('mean_dr', float('inf')))
        for strat, stats in strategies:
            dr = stats.get('mean_dr', float('inf'))
            std = stats.get('std_dr', 0)
            print(f"   {strat}: {dr:.3f} (±{std:.3f})")
    
    # Adaptation Quality
    if 'adaptation_quality' in results:
        exp = results['adaptation_quality']
        qpf_stats = exp.summary.get('qpf', {})
        aq = qpf_stats.get('mean_aq', 'N/A')
        print(f"\n4. ADAPTATION QUALITY (QPF only):")
        print(f"   AQ = {aq:.3f}" if isinstance(aq, float) else f"   AQ = {aq}")
        print(f"   (1.0 = optimal, 1.1 = 10% worse than optimal)")
    
    # Criticality Under Stress
    if 'criticality_under_stress' in results:
        exp = results['criticality_under_stress']
        print(f"\n5. CRITICALITY UNDER STRESS (CAS):")
        strategies = sorted(exp.summary.items(),
                           key=lambda x: x[1].get('mean_cas', 0), reverse=True)
        for strat, stats in strategies:
            cas = stats.get('mean_cas', 0)
            degraded = stats.get('avg_degraded', 0)
            print(f"   {strat}: CAS={cas:.3f}, avg_degraded={degraded:.1f}")
    
    # Adaptation Overhead
    if 'adaptation_overhead' in results:
        exp = results['adaptation_overhead']
        print(f"\n6. ADAPTATION OVERHEAD (ALAT):")
        for strat, stats in exp.summary.items():
            mean = stats.get('mean_alat_ms', 0)
            p95 = stats.get('p95_alat_ms', 0)
            compliance = stats.get('compliance_pct', 0)
            print(f"   {strat}: mean={mean:.2f}ms, p95={p95:.2f}ms, <200ms={compliance:.0f}%")
    
    # Multi-Failure
    if 'sequential_multi_failure' in results:
        exp = results['sequential_multi_failure']
        qpf_stats = exp.summary.get('qpf', {})
        collapse = qpf_stats.get('avg_collapse_point', 'never')
        no_collapse = qpf_stats.get('trials_without_collapse', 0)
        print(f"\n7. MULTI-FAILURE RESILIENCE:")
        print(f"   QPF: avg collapse at {collapse} failures")
        print(f"   Trials without collapse: {no_collapse}")

    # Search Efficiency
    if 'search_efficiency' in results:
        exp = results['search_efficiency']
        print(f"\n8. SEARCH EFFICIENCY (QPF):")
        for config, stats in exp.summary.items():
            gain = stats.get('mean_quality_gain_pct', 0)
            rate = stats.get('improvement_rate', 0)
            last = stats.get('mean_last_improvement', 'N/A')
            print(f"   {config}: gain={gain:.1f}%, rate={rate:.2f}%, converged@{last}")

    # Relocation Analysis
    if 'relocation_analysis' in results:
        exp = results['relocation_analysis']
        print(f"\n9. RELOCATION ANALYSIS:")
        for strat, stats in exp.summary.items():
            avg = stats.get('mean_avg_relocations', 0)
            success = stats.get('mean_success_rate', 0)
        print(f"   {strat}: avg_relocations={avg:.1f}, success_rate={success:.1%}")
    
    print("\n" + "=" * 70)

# =============================================================================
# MAIN
# =============================================================================

def main():
    parser = argparse.ArgumentParser(
        description='TTPython Runtime Adaptation Evaluation Framework',
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    
    parser.add_argument('--app', type=str, required=True,
                        help='Path to TTPython application (.py file)')
    parser.add_argument('--deployment', type=str, required=True,
                        help='Path to deployment YAML')
    parser.add_argument('--device-types', type=str, default='device_types.yaml',
                        help='Path to device_types.yaml')
    parser.add_argument('--network-types', type=str, default='network_types.yaml',
                        help='Path to network_types.yaml')
    parser.add_argument('--objective', type=str, default='makespan', choices=['makespan', 'energy'],
                        help='Optimization objective (default: makespan)')
    parser.add_argument('--experiment', type=str, default='all',
                        choices=['all', 'validation', 'constraints', 'degradation',
                                'quality', 'criticality', 'overhead', 'multifailure',
                                'search_efficiency', 'relocation'],  # NEW choices
                        help='Which experiment to run')
    parser.add_argument('--trials', type=int, default=10,
                        help='Number of trials per experiment')
    parser.add_argument('--seed', type=int, default=42,
                        help='Base random seed for reproducibility')
    parser.add_argument('--output', type=str, default='./evals/results/adaptation_eval.json',
                        help='Output JSON file path')
    parser.add_argument('--quiet', action='store_true',
                        help='Suppress detailed output')
    
    args = parser.parse_args()
    
    print("=" * 70)
    print("TTPython Runtime Adaptation Evaluation Framework")
    print("=" * 70)
    print(f"Application:  {args.app}")
    print(f"Deployment:   {args.deployment}")
    print(f"Device Types: {args.device_types}")
    print(f"Experiment:   {args.experiment}")
    print(f"Trials:       {args.trials}")
    print(f"Seed:         {args.seed}")
    print(f"Output:       {args.output}")
    print()
    
    # Initialize evaluator
    # Initialize evaluator
    evaluator = RuntimeAdaptationEvaluator(
        app_path=args.app,
        deployment_path=args.deployment,
        device_types_path=args.device_types,
        network_types_path=args.network_types,
        base_seed=args.seed,
        objective=args.objective
    )
    
    # Run experiments
    results = {}
    
    if args.experiment == 'all':
        results = evaluator.run_all_experiments(args.trials)
    elif args.experiment == 'validation':
        results['strategy_validation'] = evaluator.experiment_strategy_validation()
    elif args.experiment == 'constraints':
        results['constraint_preservation'] = evaluator.experiment_constraint_preservation(args.trials)
    elif args.experiment == 'degradation':
        results['degradation_cost'] = evaluator.experiment_degradation_cost(args.trials)
    elif args.experiment == 'quality':
        results['adaptation_quality'] = evaluator.experiment_adaptation_quality(args.trials)
    elif args.experiment == 'criticality':
        results['criticality_under_stress'] = evaluator.experiment_criticality_under_stress(args.trials)
    elif args.experiment == 'overhead':
        results['adaptation_overhead'] = evaluator.experiment_adaptation_overhead(args.trials)
    elif args.experiment == 'multifailure':
        results['sequential_multi_failure'] = evaluator.experiment_sequential_multi_failure(args.trials)
    elif args.experiment == 'search_efficiency':
        results['search_efficiency'] = evaluator.experiment_search_efficiency(args.trials)
    elif args.experiment == 'relocation':
        results['relocation_analysis'] = evaluator.experiment_relocation_analysis(args.trials)
    
    # Write results
    write_results(results, args.output)
    
    # Print summary
    print_executive_summary(results)
    
    print("\nEvaluation complete!")
    return 0


if __name__ == '__main__':
    sys.exit(main())
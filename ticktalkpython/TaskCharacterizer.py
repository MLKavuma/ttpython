# Builds ON TOP of existing UnifiedGraph and ObjectiveCalculator

from .UnifiedGraph import UnifiedPlacementGraph, PlacementNode
from .ObjectiveCalculator import ObjectiveCalculator
from typing import Dict, List, Set, Optional, Tuple
import yaml
import json

class TaskProfile:
    """
    Wraps a PlacementNode with additional runtime metadata.
    Compatible with existing PlacementNode structure.
    """
    def __init__(self, placement_node: PlacementNode, ttgraph, criticality_rules: Optional[dict] = None):
        # Existing PlacementNode data
        self.sq_name = placement_node.sq.sq_name
        self.function_name = placement_node.sq.function_name
        self.app_id = placement_node.app_id
        
        # Execution characteristics (from PlacementNode)
        self.execution_time = placement_node.execution_time or 0.01
        self.energy_cost = placement_node.energy_cost or 0.0
        
        # Hardware constraints (from TTSQ)
        self.constraints = self._extract_constraints(placement_node.sq)
        
        # Criticality (heuristic based on function name/position)
        self.criticality_rules = criticality_rules or {}
        self.criticality = self._infer_criticality(placement_node.sq, ttgraph)
        
        # Communication (from TTGraph structure)
        self.produces = self._get_output_ports(placement_node.sq)
        self.consumes = self._get_input_ports(placement_node.sq)
    
    def _extract_constraints(self, sq):
        """Extract hardware requirements from SQ constraints."""
        if not hasattr(sq, 'constraints') or not sq.constraints:
            return []
        # Constraints are TTQCComponentName objects
        return [c.name for c in sq.constraints]
    
    def _infer_criticality(self, sq, ttgraph):
        """
        Infer task criticality based on:
        1. User-provided criticality config (highest priority)
        2. Pattern matching in config
        3. Heuristic analysis (fallback)
    
        :param sq: TTSQ object
        :param ttgraph: TTGraph for structural analysis
        :return: Criticality level string
        """
        function_name = sq.function_name
    
        # Strategy 1: Exact function name match in config
        if function_name in self.criticality_rules:
            return self.criticality_rules[function_name]
    
        # Strategy 2: Pattern matching in config
        for pattern, criticality in self.criticality_rules.items():
            if '*' in pattern and self._pattern_matches(pattern, function_name):
                return criticality
    
        # Strategy 3: Heuristic fallback
        return self._heuristic_criticality(sq, ttgraph)

    def _pattern_matches(self, pattern: str, function_name: str) -> bool:
        """
        Check if pattern matches function name.
    
        Same logic as ConstraintLoader for consistency.
    
        :param pattern: Pattern with wildcards
        :param function_name: Function name to match
        :return: True if matches
        """
        if '*' not in pattern:
            return False
    
        if pattern.startswith('*') and pattern.endswith('*'):
            # Contains: '*fusion*'
            inner = pattern.strip('*')
            return inner in function_name
        elif pattern.startswith('*'):
            # Suffix: '*_sampler'
            suffix = pattern[1:]
            return function_name.endswith(suffix)
        elif pattern.endswith('*'):
            # Prefix: 'process_*'
            prefix = pattern[:-1]
            return function_name.startswith(prefix)
        else:
            # Middle wildcard: 'camera_*_process'
            parts = pattern.split('*')
            if len(parts) == 2:
                return function_name.startswith(parts[0]) and function_name.endswith(parts[1])
    
        return False
    

    def _heuristic_criticality(self, sq, ttgraph):
        """
        Heuristic-based criticality inference (fallback).
    
        Rules:
        - Samplers (data sources) are essential
        - Write/output tasks are important
        - Processing tasks are normal
    
        :param sq: TTSQ object
        :param ttgraph: TTGraph
        :return: Criticality level
        """
        func_lower = sq.function_name.lower()
    
        # Samplers are data sources - essential
        if 'sampler' in func_lower or 'sensor' in func_lower:
            return 'essential'
    
        # Output tasks - important but not critical
        if 'write' in func_lower or 'output' in func_lower or 'save' in func_lower:
            return 'important'
    
        # Fusion tasks - important for application logic
        if 'fusion' in func_lower or 'merge' in func_lower:
            return 'important'
    
        # Default: normal priority
        return 'normal'
    
    
    def _get_output_ports(self, sq):
        """Get data symbols this SQ produces."""
        return [opp.data_name for opp in sq.opps] if hasattr(sq, 'opps') else []
    
    def _get_input_ports(self, sq):
        """Get data symbols this SQ consumes."""
        return [ipp.data_name for ipp in sq.ipps] if hasattr(sq, 'ipps') else []
    
    def to_dict(self):
        """Serialize to dict for YAML output."""
        return {
            'sq_name': self.sq_name,
            'function_name': self.function_name,
            'app_id': self.app_id,
            'execution_time': self.execution_time,
            'energy_cost': self.energy_cost,
            'constraints': self.constraints,
            'criticality': self.criticality,
            'produces': self.produces,
            'consumes': self.consumes
        }


class TaskCharacterizer:
    """
    Generates task characterization database from UnifiedGraph.
    Works with existing QPF infrastructure.
    """
    
    def __init__(self, unified_graph: UnifiedPlacementGraph, criticality_config: Optional[str] = None):
        """
        Initialize TaskCharacterizer.
        :param unified_graph: UnifiedPlacementGraph to characterize
        :param criticality_config: Optional path to criticality_config.yaml
        """

        self.unified_graph = unified_graph
        self.calc = ObjectiveCalculator()
        self.criticality_rules = self._load_criticality_config(criticality_config) if criticality_config else {}
    
    def _load_criticality_config(self, config_file: Optional[str]) -> dict:
        """
        Load criticality configuration from YAML.
    
        Expected format:
        ```yaml
            criticality_rules:
                # By function name
                camera_sampler: essential
                lidar_sampler: essential
            process_camera: important
            write_to_file: normal
      
            # By pattern
            '*_sampler': essential
            '*_fusion': important
        ```
    
        :param config_file: Path to criticality YAML
        :return: Dict mapping function names/patterns to criticality levels
        """
        import yaml
        from . import DebugLogger
        logger = DebugLogger.get_logger('TaskCharacterizer')

        if config_file is None:
            logger.debug("No criticality config provided, using defaults")
            return {}
    
        try:
            with open(config_file, 'r') as f:
                config = yaml.safe_load(f)
        
            rules = config.get('criticality_rules', {})
            logger.info(f"Loaded {len(rules)} criticality rules from {config_file}")
            return rules
    
        except FileNotFoundError:
            logger.warning(f"Criticality config not found: {config_file}, using defaults")
            return {}
        except Exception as e:
            logger.warning(f"Error loading criticality config: {e}, using defaults")
            return {}

    def generate_characterization(self, output_file='task_characterization.yaml'):
        """
        Generate task profiles and placement patterns.
        Uses existing PlacementNodes from UnifiedGraph.
        """
        characterization = {
            'tasks': {},
            'placement_patterns': []
        }
        
        # Generate task profiles from PlacementNodes
        for app_id, app_data in self.unified_graph.applications.items():
            ttgraph = app_data['graph']
            
            # Get PlacementNodes for this app
            app_nodes = self.unified_graph.get_nodes_for_app(app_id)
            
            # Create profiles (one per unique SQ, aggregate across devices)
            sq_profiles = {}
            for node in app_nodes:
                sq_name = node.sq.sq_name
                if sq_name not in sq_profiles:
                    profile = TaskProfile(node, ttgraph, self.criticality_rules)
                    sq_profiles[sq_name] = profile
            
            # Add to characterization
            for sq_name, profile in sq_profiles.items():
                characterization['tasks'][sq_name] = profile.to_dict()
        
        # Generate placement patterns (analyze TTGraph structure)
        patterns = self._generate_patterns()
        characterization['placement_patterns'] = patterns
        
        # Write to YAML
        with open(output_file, 'w') as f:
            yaml.dump(characterization, f, default_flow_style=False)
        
        return characterization
    
    def _generate_patterns(self):
        """
        Analyze TTGraph to extract placement heuristics.
        Uses existing ObjectiveCalculator for analysis.
        """
        patterns = []
        
        # Pattern 1: Co-locate tasks with high communication
        # (analyze edges in UnifiedGraph)
        colocate_pairs = []
        for src, dst, symbol in self.unified_graph.edges:
            # High communication = should be co-located
            colocate_pairs.append([src.sq.sq_name, dst.sq.sq_name])
        
        if colocate_pairs:
            patterns.append({
                'name': 'colocate_high_communication',
                'description': 'Keep communicating tasks together to minimize latency',
                'task_pairs': colocate_pairs[:10]  # Limit to top 10
            })
        
        # Pattern 2: Critical path tasks get priority
        # (would need critical path analysis - simplified for now)
        critical_tasks = [
            node.sq.sq_name for node in self.unified_graph.nodes
            if hasattr(node, 'sq') and 'sampler' in node.sq.function_name.lower()
        ]
        
        if critical_tasks:
            patterns.append({
                'name': 'critical_path_priority',
                'description': 'Prioritize placement of time-critical tasks',
                'tasks': critical_tasks
            })
        
        return patterns
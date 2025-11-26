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
ConstraintLoader - Generic constraint application from YAML configuration.

Eliminates hardcoded constraint assignment. Works with any TTPython application
by matching SQs to constraints via function names or SQ names.

Usage:
    loader = ConstraintLoader('constraints_camera.yaml')
    loader.apply_constraints(ttgraph)
"""

import yaml
from typing import Dict, List, Optional
from . import DebugLogger
from .Query import TTQCComponentName

logger = DebugLogger.get_logger('ConstraintLoader')


class ConstraintLoader:
    """
    Loads and applies hardware constraints from YAML configuration.
    
    Supports multiple matching strategies:
    1. By function name (e.g., 'camera_sampler' matches all SQs with that function)
    2. By SQ name (e.g., 'camera_sampler-0' matches specific SQ)
    3. By pattern matching (e.g., '*sampler' matches any function ending in 'sampler')
    """
    
    def __init__(self, constraints_file: str):
        """
        Load constraints from YAML file.
        
        Expected YAML format:
```yaml
        application:
          name: "my_app"
        
        sq_constraints:
          # By function name (applies to all SQs with this function)
          camera_sampler:
            - component: camera
              required: true
          
          # By specific SQ name
          process_camera-1:
            - component: gpu
              required: true
          
          # Pattern matching
          '*_sampler':
            - component: sensor
              required: true
```
        
        :param constraints_file: Path to constraints YAML
        """
        self.constraints_file = constraints_file
        self.constraints_config = self._load_config()
        self.sq_constraints = self.constraints_config.get('sq_constraints', {})
        
        logger.info(f"ConstraintLoader initialized: {len(self.sq_constraints)} constraint rules")
    
    def _load_config(self) -> Dict:
        """Load and validate YAML configuration."""
        try:
            with open(self.constraints_file, 'r') as f:
                config = yaml.safe_load(f)
            
            if not config:
                logger.warning(f"Empty constraints file: {self.constraints_file}")
                return {}
            
            if 'sq_constraints' not in config:
                logger.warning(f"No 'sq_constraints' section in {self.constraints_file}")
                return {'sq_constraints': {}}
            
            return config
        
        except FileNotFoundError:
            logger.error(f"Constraints file not found: {self.constraints_file}")
            raise
        except yaml.YAMLError as e:
            logger.error(f"Invalid YAML in {self.constraints_file}: {e}")
            raise
    
    def apply_constraints(self, ttgraph) -> int:
        """
        Apply constraints from config to TTGraph SQs.
        
        Modifies TTGraph in-place by setting sq.constraints attribute.
        
        :param ttgraph: TTGraph object with SQs
        :return: Number of SQs with constraints applied
        """
        if not self.sq_constraints:
            logger.warning("No constraints to apply")
            return 0
        
        sqs_list = ttgraph.sqs if isinstance(ttgraph.sqs, list) else list(ttgraph.sqs.values())
        constraints_applied = 0
        
        for sq in sqs_list:
            constraints = self._find_constraints_for_sq(sq)
            
            if constraints:
                sq.constraints = constraints
                constraints_applied += 1
                constraint_names = [c.name for c in constraints]
                logger.debug(f"Applied to {sq.sq_name}: {constraint_names}")
        
        logger.info(f"Applied constraints to {constraints_applied}/{len(sqs_list)} SQs")
        return constraints_applied
    
    def _find_constraints_for_sq(self, sq) -> List:
        """
        Find matching constraints for an SQ.
    
        Tries multiple matching strategies in order:
        1. TTConstraint name match (from TTPython code)
        2. Exact SQ name match
        3. Function name match
        4. Pattern match
    
        :param sq: TTSQ object
        :return: List of TTQCComponentName constraints
        """
        from .Query import TTQCEnsembleName
    
        # Strategy 0: Check for TTConstraint name (from original TTPython code)
        # These are stored in sq.constraints as TTQCEnsembleName objects
        if hasattr(sq, 'constraints') and sq.constraints:
            for constraint in sq.constraints:
                if isinstance(constraint, TTQCEnsembleName):
                    # TTConstraint(name="cav0") creates TTQCEnsembleName("cav0")
                    # Keep this as-is, it's already the right format
                    continue
    
        # Strategy 1: Exact SQ name match (highest priority for YAML)
        if sq.sq_name in self.sq_constraints:
            return self._build_constraints(self.sq_constraints[sq.sq_name])
    
        # Strategy 2: Function name match
        if sq.function_name in self.sq_constraints:
            return self._build_constraints(self.sq_constraints[sq.function_name])
    
        # Strategy 3: Pattern matching
        for pattern, constraint_spec in self.sq_constraints.items():
            if self._pattern_matches(pattern, sq.function_name):
                return self._build_constraints(constraint_spec)
    
        # No constraints found
        return []
    
    def _pattern_matches(self, pattern: str, function_name: str) -> bool:
        """
        Check if pattern matches function name.
        
        Supports:
        - Wildcard prefix: '*_sampler' matches 'camera_sampler', 'lidar_sampler'
        - Wildcard suffix: 'process_*' matches 'process_camera', 'process_lidar'
        - Contains: '*fusion*' matches 'local_fusion', 'global_fusion'
        
        :param pattern: Pattern string with wildcards
        :param function_name: Function name to match
        :return: True if matches
        """
        if '*' not in pattern:
            return False
        
        # Convert pattern to parts
        if pattern.startswith('*') and pattern.endswith('*'):
            # Contains match: '*fusion*'
            inner = pattern.strip('*')
            return inner in function_name
        elif pattern.startswith('*'):
            # Suffix match: '*_sampler'
            suffix = pattern[1:]
            return function_name.endswith(suffix)
        elif pattern.endswith('*'):
            # Prefix match: 'process_*'
            prefix = pattern[:-1]
            return function_name.startswith(prefix)
        else:
            # Middle wildcard: 'camera_*_process'
            parts = pattern.split('*')
            if len(parts) == 2:
                return function_name.startswith(parts[0]) and function_name.endswith(parts[1])
        
        return False
    
    def _build_constraints(self, constraint_spec: List[Dict]) -> List:
        """
        Build TTQCComponentName constraint objects from spec.
        
        :param constraint_spec: List of constraint dicts from YAML
        :return: List of TTQCComponentName objects
        """
        constraints = []
        
        for spec in constraint_spec:
            component = spec.get('component')
            if component:
                constraints.append(TTQCComponentName(component))
        
        return constraints
    
    def get_constraint_summary(self) -> str:
        """
        Generate human-readable summary of constraints.
        
        :return: Summary string
        """
        lines = [
            "=== Constraint Configuration ===",
            f"Source: {self.constraints_file}",
            f"Rules: {len(self.sq_constraints)}",
            ""
        ]
        
        for target, constraint_spec in self.sq_constraints.items():
            components = [spec.get('component') for spec in constraint_spec]
            lines.append(f"  {target} → {components}")
        
        return "\n".join(lines)
    
    def validate_constraints(self, ttgraph) -> Dict:
        """
        Validate that constraints were applied correctly.
        
        Returns statistics about constraint coverage.
        
        :param ttgraph: TTGraph with constraints applied
        :return: Validation statistics dict
        """
        sqs_list = ttgraph.sqs if isinstance(ttgraph.sqs, list) else list(ttgraph.sqs.values())
        
        total_sqs = len(sqs_list)
        constrained_sqs = sum(1 for sq in sqs_list if hasattr(sq, 'constraints') and sq.constraints)
        unconstrained_sqs = total_sqs - constrained_sqs
        
        # Group by constraint type
        constraint_counts = {}
        for sq in sqs_list:
            if hasattr(sq, 'constraints') and sq.constraints:
                for constraint in sq.constraints:
                    component = constraint.name
                    constraint_counts[component] = constraint_counts.get(component, 0) + 1
        
        stats = {
            'total_sqs': total_sqs,
            'constrained_sqs': constrained_sqs,
            'unconstrained_sqs': unconstrained_sqs,
            'coverage_percent': (constrained_sqs / total_sqs * 100) if total_sqs > 0 else 0,
            'constraint_counts': constraint_counts
        }
        
        return stats
    
    def print_validation_report(self, ttgraph):
        """
        Print detailed validation report.
        
        :param ttgraph: TTGraph with constraints applied
        """
        stats = self.validate_constraints(ttgraph)
        
        print("\n" + "="*60)
        print("CONSTRAINT VALIDATION REPORT")
        print("="*60)
        print(f"\nTotal SQs: {stats['total_sqs']}")
        print(f"Constrained: {stats['constrained_sqs']} ({stats['coverage_percent']:.1f}%)")
        print(f"Unconstrained: {stats['unconstrained_sqs']}")
        
        if stats['constraint_counts']:
            print("\nConstraints by type:")
            for component, count in sorted(stats['constraint_counts'].items()):
                print(f"  {component}: {count} SQs")
        
        print("="*60)


# Convenience function for simple usage
def load_and_apply_constraints(ttgraph, constraints_file: str) -> int:
    """
    Convenience function: Load constraints and apply in one call.
    
    :param ttgraph: TTGraph to apply constraints to
    :param constraints_file: Path to constraints YAML
    :return: Number of SQs with constraints applied
    """
    loader = ConstraintLoader(constraints_file)
    return loader.apply_constraints(ttgraph)
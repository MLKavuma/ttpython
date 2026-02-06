#!/usr/bin/env python3
"""
Collect and format all runtime adaptation evaluation results.
Run from the ticktalkpython directory:
    python evals/collect_results.py
"""

import json
import os
import glob
from datetime import datetime

RESULTS_DIR = "evals/results"

def load_json(filepath):
    """Load JSON file safely."""
    try:
        with open(filepath, 'r') as f:
            return json.load(f)
    except Exception as e:
        print(f"Error loading {filepath}: {e}")
        return None

def format_value(val, decimals=3):
    """Format a value for display."""
    if val is None:
        return "N/A"
    if isinstance(val, float):
        if val == float('inf'):
            return "inf"
        return f"{val:.{decimals}f}"
    return str(val)

def print_separator(char="=", width=80):
    print(char * width)

def collect_and_print_results():
    print()
    print_separator("=")
    print("TTPYTHON RUNTIME ADAPTATION EVALUATION RESULTS")
    print(f"Collected: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print_separator("=")
    
    # Find all JSON result files - sort by modification time (newest first)
    json_files = glob.glob(os.path.join(RESULTS_DIR, "*.json"))
    json_files_sorted = sorted(json_files, key=lambda x: os.path.getmtime(x), reverse=True)
    
    if not json_files_sorted:
        print(f"\nNo JSON files found in {RESULTS_DIR}/")
        print("Make sure you've run the evaluation first.")
        return
    
    # Only show adaptation evaluation files
    adaptation_files = [f for f in json_files_sorted if 'adaptation_eval' in os.path.basename(f) or 'exp' in os.path.basename(f)]
    
    print(f"\nFound {len(adaptation_files)} adaptation evaluation file(s):")
    for f in adaptation_files[:10]:  # Show first 10
        mtime = datetime.fromtimestamp(os.path.getmtime(f)).strftime('%Y-%m-%d %H:%M:%S')
        print(f"  - {os.path.basename(f)} ({mtime})")
    if len(adaptation_files) > 10:
        print(f"  ... and {len(adaptation_files) - 10} more")
    
    # Load results - NEWEST files first, don't overwrite if already loaded
    all_results = {}
    files_used = {}
    
    for filepath in json_files_sorted:
        # Only load adaptation evaluation files
        basename = os.path.basename(filepath)
        if not ('adaptation_eval' in basename or 'exp' in basename or 'debug' in basename):
            continue
            
        data = load_json(filepath)
        if data:
            for exp_name, exp_data in data.items():
                if exp_name not in all_results:  # Only use first (newest) occurrence
                    all_results[exp_name] = exp_data
                    files_used[exp_name] = basename
    
    print(f"\nUsing results from:")
    for exp_name, filename in sorted(files_used.items()):
        print(f"  - {exp_name}: {filename}")
    
    # =========================================================================
    # TABLE 1: STRATEGY VALIDATION
    # =========================================================================
    if 'strategy_validation' in all_results:
        print()
        print_separator("=")
        print("TABLE 1: STRATEGY BEHAVIOR VALIDATION")
        print_separator("-")
        
        exp = all_results['strategy_validation']
        summary = exp.get('summary', {})
        validation = summary.get('validation_results', summary)
        
        print(f"{'Strategy':<12} {'Validated':<12} {'Details'}")
        print("-" * 60)
        
        for strat in ['qpf', 'static', 'random', 'trivial']:
            validated = validation.get(f'{strat}_validated', 'N/A')
            status = "✓ PASS" if validated else "✗ FAIL"
            
            # Get details from results_by_strategy
            details = ""
            if strat in exp.get('results_by_strategy', {}):
                strat_results = exp['results_by_strategy'][strat]
                if strat_results and 'validation' in strat_results[0]:
                    v = strat_results[0]['validation']
                    if strat == 'qpf':
                        ratio = v.get('in_top_3_ratio')
                        reason = v.get('reason', '')
                        if ratio is None and reason:
                            details = f"inconclusive ({reason[:30]}...)"
                        else:
                            details = f"top-3 ratio: {format_value(ratio)}"
                    elif strat == 'static':
                        details = f"unique results: {v.get('unique_results')}/{v.get('num_runs')}"
                    elif strat == 'random':
                        details = f"unique results: {v.get('unique_results')}/{v.get('num_runs')}"
                    elif strat == 'trivial':
                        details = f"target devices: {v.get('num_target_devices')}"
            
            print(f"{strat:<12} {status:<12} {details}")
        
        all_valid = validation.get('all_validated', False)
        print("-" * 60)
        print(f"Overall: {'ALL STRATEGIES VALIDATED' if all_valid else 'SOME VALIDATIONS FAILED'}")
    
    # =========================================================================
    # TABLE 2: CONSTRAINT PRESERVATION
    # =========================================================================
    if 'constraint_preservation' in all_results:
        print()
        print_separator("=")
        print("TABLE 2: CONSTRAINT PRESERVATION")
        print_separator("-")
        
        exp = all_results['constraint_preservation']
        summary = exp.get('summary', {})
        
        print(f"{'Strategy':<12} {'Total Violations':<18} {'Avg Violations':<16} {'Zero-Violation Trials'}")
        print("-" * 70)
        
        for strat in ['qpf', 'static', 'random', 'trivial']:
            if strat in summary:
                s = summary[strat]
                total = s.get('total_violations', 'N/A')
                avg = format_value(s.get('avg_violations'))
                zero = s.get('zero_violation_trials', 'N/A')
                print(f"{strat:<12} {str(total):<18} {avg:<16} {zero}")
        
        print("-" * 70)
        print("Expected: QPF=0, Static=0, Random≥0, Trivial≥0")
    
    # =========================================================================
    # TABLE 3: DEGRADATION COST (DR)
    # =========================================================================
    if 'degradation_cost' in all_results:
        print()
        print_separator("=")
        print("TABLE 3: DEGRADATION COST (DR = post/pre makespan)")
        print_separator("-")
        
        exp = all_results['degradation_cost']
        summary = exp.get('summary', {})
        
        print(f"{'Strategy':<12} {'Mean DR':<12} {'Std DR':<12} {'Min DR':<12} {'Max DR':<12}")
        print("-" * 60)
        
        # Sort by mean_dr
        sorted_strats = sorted(summary.items(), key=lambda x: x[1].get('mean_dr', float('inf')))
        
        for strat, s in sorted_strats:
            mean = format_value(s.get('mean_dr'))
            std = format_value(s.get('std_dr'))
            min_dr = format_value(s.get('min_dr'))
            max_dr = format_value(s.get('max_dr'))
            print(f"{strat:<12} {mean:<12} {std:<12} {min_dr:<12} {max_dr:<12}")
        
        print("-" * 60)
        print("Lower DR is better (1.0 = no degradation)")
    
    # =========================================================================
    # TABLE 4: ADAPTATION QUALITY (AQ) - QPF ONLY
    # =========================================================================
    if 'adaptation_quality' in all_results:
        print()
        print_separator("=")
        print("TABLE 4: ADAPTATION QUALITY (AQ = adapted/optimal) - QPF ONLY")
        print_separator("-")
        
        exp = all_results['adaptation_quality']
        summary = exp.get('summary', {})
        
        if 'qpf' in summary:
            s = summary['qpf']
            print(f"{'Metric':<20} {'Value'}")
            print("-" * 40)
            print(f"{'Mean AQ':<20} {format_value(s.get('mean_aq'))}")
            print(f"{'Std AQ':<20} {format_value(s.get('std_aq'))}")
            print(f"{'Min AQ':<20} {format_value(s.get('min_aq'))}")
            print(f"{'Max AQ':<20} {format_value(s.get('max_aq'))}")
            print("-" * 40)
            print("AQ=1.0 is optimal; AQ=1.1 means 10% worse than optimal")
    
    # =========================================================================
    # TABLE 5: CRITICALITY UNDER STRESS (CAS)
    # =========================================================================
    if 'criticality_under_stress' in all_results:
        print()
        print_separator("=")
        print("TABLE 5: CRITICALITY UNDER STRESS (CAS)")
        print_separator("-")
        
        exp = all_results['criticality_under_stress']
        summary = exp.get('summary', {})
        
        print(f"{'Strategy':<12} {'Mean CAS':<12} {'Std CAS':<12} {'Min CAS':<12} {'Avg Degraded':<14}")
        print("-" * 65)
        
        # Sort by mean_cas descending (higher is better)
        sorted_strats = sorted(summary.items(), key=lambda x: x[1].get('mean_cas', 0), reverse=True)
        
        for strat, s in sorted_strats:
            mean = format_value(s.get('mean_cas'))
            std = format_value(s.get('std_cas'))
            min_cas = format_value(s.get('min_cas'))
            degraded = format_value(s.get('avg_degraded'), 1)
            print(f"{strat:<12} {mean:<12} {std:<12} {min_cas:<12} {degraded:<14}")
        
        print("-" * 65)
        print("Higher CAS is better (1.0 = all critical tasks preserved)")
    
    # =========================================================================
    # TABLE 6: ADAPTATION OVERHEAD (ALAT)
    # =========================================================================
    if 'adaptation_overhead' in all_results:
        print()
        print_separator("=")
        print("TABLE 6: ADAPTATION OVERHEAD (ALAT in milliseconds)")
        print_separator("-")
        
        exp = all_results['adaptation_overhead']
        summary = exp.get('summary', {})
        
        print(f"{'Strategy':<12} {'Mean':<10} {'Std':<10} {'P50':<10} {'P95':<10} {'P99':<10} {'Max':<10} {'<200ms %':<10}")
        print("-" * 85)
        
        for strat in ['qpf', 'static', 'random', 'trivial']:
            if strat in summary:
                s = summary[strat]
                mean = format_value(s.get('mean_alat_ms'), 2)
                std = format_value(s.get('std_alat_ms'), 2)
                p50 = format_value(s.get('p50_alat_ms'), 2)
                p95 = format_value(s.get('p95_alat_ms'), 2)
                p99 = format_value(s.get('p99_alat_ms'), 2)
                max_v = format_value(s.get('max_alat_ms'), 2)
                compliance = format_value(s.get('compliance_pct'), 0)
                print(f"{strat:<12} {mean:<10} {std:<10} {p50:<10} {p95:<10} {p99:<10} {max_v:<10} {compliance:<10}")
        
        print("-" * 85)
        print("Design requirement: All strategies < 200ms")
    
    # =========================================================================
    # TABLE 7: SEQUENTIAL MULTI-FAILURE RESILIENCE
    # =========================================================================
    if 'sequential_multi_failure' in all_results:
        print()
        print_separator("=")
        print("TABLE 7: SEQUENTIAL MULTI-FAILURE RESILIENCE (QPF)")
        print_separator("-")
        
        exp = all_results['sequential_multi_failure']
        summary = exp.get('summary', {})
        
        if 'qpf' in summary:
            s = summary['qpf']
            print(f"{'Metric':<30} {'Value'}")
            print("-" * 50)
            print(f"{'Trials':<30} {s.get('num_trials', 'N/A')}")
            print(f"{'Max Failures Tested':<30} {s.get('max_failures_tested', 'N/A')}")
            print(f"{'Avg Collapse Point':<30} {format_value(s.get('avg_collapse_point'))}")
            print(f"{'Min Collapse Point':<30} {s.get('min_collapse_point', 'N/A')}")
            print(f"{'Trials Without Collapse':<30} {s.get('trials_without_collapse', 'N/A')}")
        
        # Print trajectory details if available
        results = exp.get('results_by_strategy', {}).get('qpf', [])
        if results and 'snapshots' in results[0]:
            print()
            print("Sample Trajectory (Trial 1):")
            print(f"{'Failures':<10} {'CAS':<10} {'DR':<10} {'Active Tasks':<14}")
            print("-" * 45)
            for snap in results[0].get('snapshots', [])[:5]:  # First 5 failures
                print(f"{snap.get('failure_num', 'N/A'):<10} "
                      f"{format_value(snap.get('cas')):<10} "
                      f"{format_value(snap.get('dr')):<10} "
                      f"{snap.get('tasks_active', 'N/A'):<14}")
            if len(results[0].get('snapshots', [])) > 5:
                print("...")
        
        print("-" * 50)
        print("Collapse = CAS < 0.5")
    
    # =========================================================================
    # EXECUTIVE SUMMARY
    # =========================================================================
    print()
    print_separator("=")
    print("EXECUTIVE SUMMARY")
    print_separator("=")
    
    findings = []
    
    # Validation
    if 'strategy_validation' in all_results:
        summary = all_results['strategy_validation'].get('summary', {})
        validation = summary.get('validation_results', summary)
        all_valid = validation.get('all_validated', False)
        findings.append(f"Strategy Validation: {'PASS' if all_valid else 'FAIL'}")
    
    # Best DR
    if 'degradation_cost' in all_results:
        summary = all_results['degradation_cost'].get('summary', {})
        if summary:
            best = min(summary.items(), key=lambda x: x[1].get('mean_dr', float('inf')))
            findings.append(f"Lowest Degradation (DR): {best[0]} ({format_value(best[1].get('mean_dr'))})")
    
    # AQ
    if 'adaptation_quality' in all_results:
        summary = all_results['adaptation_quality'].get('summary', {})
        if 'qpf' in summary:
            aq = summary['qpf'].get('mean_aq')
            findings.append(f"QPF Adaptation Quality (AQ): {format_value(aq)}")
    
    # Best CAS
    if 'criticality_under_stress' in all_results:
        summary = all_results['criticality_under_stress'].get('summary', {})
        if summary:
            best = max(summary.items(), key=lambda x: x[1].get('mean_cas', 0))
            findings.append(f"Best Critical Preservation (CAS): {best[0]} ({format_value(best[1].get('mean_cas'))})")
    
    # ALAT compliance
    if 'adaptation_overhead' in all_results:
        summary = all_results['adaptation_overhead'].get('summary', {})
        all_compliant = all(s.get('compliance_pct', 0) == 100 for s in summary.values())
        findings.append(f"ALAT Compliance (<200ms): {'ALL PASS' if all_compliant else 'SOME EXCEED'}")
    
    for f in findings:
        print(f"• {f}")
    
    print()
    print_separator("=")
    print("END OF RESULTS")
    print_separator("=")
    print()

if __name__ == '__main__':
    collect_and_print_results()
"""
Polymarket Rounding Rules Utility

CRITICAL: Polymarket uses Wunderground as resolution source.
Wunderground displays temperatures in whole degrees FAHRENHEIT.

For F markets: Simple ±0.5°F rounding
For C markets: Double rounding chain:
  1. Actual temp → rounded to whole °F by Wunderground
  2. Whole °F → converted to °C
  3. °C value → rounded to whole °C for resolution

This module calculates EFFECTIVE thresholds that account for this chain.
"""

import math
from typing import Tuple
from loguru import logger


def f_to_c(f: float) -> float:
    """Convert Fahrenheit to Celsius."""
    return (f - 32) * 5 / 9


def c_to_f(c: float) -> float:
    """Convert Celsius to Fahrenheit."""
    return c * 9 / 5 + 32


def standard_round(x: float) -> int:
    """
    Standard rounding (round half UP), NOT banker's rounding.
    
    Python's round() uses banker's rounding where 0.5 rounds to nearest even:
    - round(47.5) = 47 (banker's)
    - standard_round(47.5) = 48 (standard)
    
    Most weather services use standard rounding.
    """
    return math.floor(x + 0.5)


def get_effective_threshold_f(threshold_f: float, comparison: str) -> float:
    """
    Get effective threshold for Fahrenheit markets.
    
    Wunderground rounds to whole °F using standard rounding (0.5 rounds up).
    
    Args:
        threshold_f: The bracket threshold in Fahrenheit
        comparison: 'gte' (>=), 'lte' (<=), 'gt' (>), 'lt' (<)
    
    Returns:
        Effective threshold in Fahrenheit (actual temp that triggers condition)
    """
    if comparison == 'gte':
        # For >= X°F: actual must round to X or higher
        # Minimum actual that rounds to X is X - 0.5
        return threshold_f - 0.5
    elif comparison == 'lte':
        # For <= X°F: actual must round to X or lower
        # Maximum actual that rounds to X is X + 0.5 - epsilon
        return threshold_f + 0.5
    elif comparison == 'gt':
        # For > X°F: actual must round to X+1 or higher
        return threshold_f + 0.5
    elif comparison == 'lt':
        # For < X°F: actual must round to X-1 or lower
        return threshold_f - 0.5
    else:
        raise ValueError(f"Unknown comparison: {comparison}")


def get_effective_threshold_c(threshold_c: float, comparison: str) -> float:
    """
    Get effective threshold for Celsius markets.
    
    CRITICAL: Wunderground displays in °F. For C markets, the chain is:
    1. Actual temp (in C)
    2. Convert to F
    3. Wunderground rounds to whole °F
    4. Convert back to C
    5. Round to whole °C for resolution
    
    We work BACKWARDS to find the actual C temp that triggers the condition.
    
    Args:
        threshold_c: The bracket threshold in Celsius (e.g., 9 for >=9°C)
        comparison: 'gte' (>=), 'lte' (<=), 'gt' (>), 'lt' (<)
    
    Returns:
        Effective threshold in Celsius (actual temp that triggers condition)
    """
    if comparison == 'gte':
        # We need: round_C(F_to_C(round_F(C_to_F(actual_C)))) >= threshold_c
        # Work backwards:
        
        # Step 5: round_C(x) >= threshold_c means x >= threshold_c - 0.5
        min_c_before_final_round = threshold_c - 0.5
        
        # Step 4: F_to_C(rounded_F) >= min_c_before_final_round
        # Step 3: rounded_F >= C_to_F(min_c_before_final_round)
        min_f_rounded_needed = c_to_f(min_c_before_final_round)
        
        # rounded_F is an integer, so we need the smallest integer >= min_f_rounded_needed
        min_f_whole = math.ceil(min_f_rounded_needed)
        
        # Step 2: For Wunderground to show min_f_whole, actual_F >= min_f_whole - 0.5
        min_actual_f = min_f_whole - 0.5
        
        # Step 1: Convert back to actual C
        effective_c = f_to_c(min_actual_f)
        
        logger.debug(f">='{threshold_c}°C: chain is actual_C >= {effective_c:.3f} "
                    f"-> actual_F >= {min_actual_f}°F -> rounds to >= {min_f_whole}°F "
                    f"-> {f_to_c(min_f_whole):.3f}°C -> rounds to >= {threshold_c}°C")
        
        return effective_c
        
    elif comparison == 'lte':
        # We need: round_C(F_to_C(round_F(C_to_F(actual_C)))) <= threshold_c
        # Work backwards:
        
        # Step 5: round_C(x) <= threshold_c means x < threshold_c + 0.5
        max_c_before_final_round = threshold_c + 0.5
        
        # Step 4: F_to_C(rounded_F) < max_c_before_final_round
        # Step 3: rounded_F < C_to_F(max_c_before_final_round)
        max_f_rounded_allowed = c_to_f(max_c_before_final_round)
        
        # rounded_F is an integer, so we need the largest integer < max_f_rounded_allowed
        max_f_whole = math.floor(max_f_rounded_allowed)
        if max_f_whole == max_f_rounded_allowed:
            max_f_whole -= 1  # If exactly on boundary, go one lower
        
        # Step 2: For Wunderground to show max_f_whole, actual_F < max_f_whole + 0.5
        max_actual_f = max_f_whole + 0.5
        
        # Step 1: Convert back to actual C
        effective_c = f_to_c(max_actual_f)
        
        return effective_c
        
    elif comparison == 'gt':
        # > threshold_c is same as >= threshold_c + 1
        return get_effective_threshold_c(threshold_c + 1, 'gte')
        
    elif comparison == 'lt':
        # < threshold_c is same as <= threshold_c - 1
        return get_effective_threshold_c(threshold_c - 1, 'lte')
    
    else:
        raise ValueError(f"Unknown comparison: {comparison}")


def get_effective_range_c(min_c: float, max_c: float) -> Tuple[float, float]:
    """
    Get effective range for Celsius range brackets (e.g., 8-9°C).
    
    A range bracket wins if the rounded temperature falls within [min_c, max_c].
    
    Returns:
        Tuple of (effective_min, effective_max) in Celsius
    """
    # Minimum actual temp that rounds to min_c
    effective_min = get_effective_threshold_c(min_c, 'gte')
    
    # Maximum actual temp that rounds to max_c (exclusive upper bound)
    effective_max = get_effective_threshold_c(max_c, 'lte')
    
    return effective_min, effective_max


def get_effective_range_f(min_f: float, max_f: float) -> Tuple[float, float]:
    """
    Get effective range for Fahrenheit range brackets (e.g., 42-43°F).
    
    Returns:
        Tuple of (effective_min, effective_max) in Fahrenheit
    """
    # Minimum actual temp that rounds to min_f
    effective_min = min_f - 0.5
    
    # Maximum actual temp that rounds to max_f (exclusive upper bound)
    effective_max = max_f + 0.5
    
    return effective_min, effective_max


def verify_resolution(actual_c: float, threshold_c: float, comparison: str) -> Tuple[bool, str]:
    """
    Verify how a temperature would resolve given PM's rounding rules.
    
    Args:
        actual_c: Actual temperature in Celsius
        threshold_c: Bracket threshold in Celsius
        comparison: 'gte', 'lte', 'gt', 'lt'
    
    Returns:
        Tuple of (would_resolve_yes, explanation_string)
    """
    # Trace through the rounding chain using standard rounding (NOT banker's)
    actual_f = c_to_f(actual_c)
    rounded_f = standard_round(actual_f)  # Standard rounding (0.5 rounds up)
    converted_c = f_to_c(rounded_f)
    rounded_c = standard_round(converted_c)
    
    explanation = (f"Actual: {actual_c:.2f}°C = {actual_f:.2f}°F "
                  f"-> Wunderground: {rounded_f}°F "
                  f"-> {converted_c:.2f}°C -> Rounds to: {rounded_c}°C")
    
    if comparison == 'gte':
        result = rounded_c >= threshold_c
        explanation += f" | >={threshold_c}°C? {result}"
    elif comparison == 'lte':
        result = rounded_c <= threshold_c
        explanation += f" | <={threshold_c}°C? {result}"
    elif comparison == 'gt':
        result = rounded_c > threshold_c
        explanation += f" | >{threshold_c}°C? {result}"
    elif comparison == 'lt':
        result = rounded_c < threshold_c
        explanation += f" | <{threshold_c}°C? {result}"
    else:
        raise ValueError(f"Unknown comparison: {comparison}")
    
    return result, explanation


# Test the module
if __name__ == "__main__":
    print("=" * 60)
    print("CELSIUS MARKET EFFECTIVE THRESHOLDS")
    print("=" * 60)
    
    test_thresholds_c = [9, 0, -2, 5, 10, 2]
    for t in test_thresholds_c:
        eff = get_effective_threshold_c(t, 'gte')
        print(f">={t}°C: Effective threshold = {eff:.3f}°C (delta = {eff - t + 0.5:.3f}°C)")
    
    print("\n" + "=" * 60)
    print("FAHRENHEIT MARKET EFFECTIVE THRESHOLDS")
    print("=" * 60)
    
    test_thresholds_f = [42, 43, 76, 77]
    for t in test_thresholds_f:
        eff = get_effective_threshold_f(t, 'gte')
        print(f">={t}°F: Effective threshold = {eff:.1f}°F")
    
    print("\n" + "=" * 60)
    print("RANGE BRACKET EFFECTIVE RANGES")
    print("=" * 60)
    
    # Test C range
    eff_min, eff_max = get_effective_range_c(8, 9)
    print(f"8-9°C range: Effective range = [{eff_min:.3f}, {eff_max:.3f}]°C")
    
    # Test F range
    eff_min_f, eff_max_f = get_effective_range_f(42, 43)
    print(f"42-43°F range: Effective range = [{eff_min_f:.1f}, {eff_max_f:.1f}]°F")
    
    print("\n" + "=" * 60)
    print("VERIFY SEOUL CASE (8.89°C, >=9°C)")
    print("=" * 60)
    
    result, explanation = verify_resolution(8.89, 9, 'gte')
    print(explanation)
    print(f"Expected: YES, Got: {'YES' if result else 'NO'}")
    
    # Test edge case
    print("\n--- Edge case: 8.5°C vs >=9°C ---")
    result, explanation = verify_resolution(8.5, 9, 'gte')
    print(explanation)
    
    print("\n--- Edge case: 8.6°C vs >=9°C ---")
    result, explanation = verify_resolution(8.6, 9, 'gte')
    print(explanation)
    
    print("\n--- Edge case: 8.611°C vs >=9°C ---")
    result, explanation = verify_resolution(8.611, 9, 'gte')
    print(explanation)

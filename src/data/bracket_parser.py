"""Bracket parser with critical bug fixes.

Bug Fix #2: Fixed bracket range regex to handle hyphens correctly.
Bug Fix #1: Added to_celsius() method for unit conversion before probability calculations.
"""

import re
from typing import Tuple

from loguru import logger

from ..core.models import Bracket, BracketType


def detect_bracket_type(title: str) -> BracketType:
    """Detect bracket type from title.

    Args:
        title: Bracket title string

    Returns:
        BracketType enum value
    """
    title_lower = title.lower()

    # Check for unbounded types first
    if "or below" in title_lower or "and below" in title_lower or "lower" in title_lower:
        return BracketType.LOWER_UNBOUNDED
    elif "or higher" in title_lower or "or above" in title_lower or "and above" in title_lower or "higher" in title_lower:
        return BracketType.UPPER_UNBOUNDED

    # Check for range (has hyphen or dash between numbers)
    # Look for pattern like "24-25" or "24 - 25"
    if re.search(r'\d+\s*[-–]\s*\d+', title):
        return BracketType.RANGE

    # Single degree
    return BracketType.SINGLE_DEGREE


def extract_temp_unit(title: str) -> str:
    """Extract temperature unit from title.

    Bug Fix: Check for explicit degree symbols FIRST before single letters.
    The old code matched 'F' in "February" before finding '°C'.

    Args:
        title: Bracket title string

    Returns:
        'F' or 'C'
    """
    # Check explicit degree symbols FIRST (most reliable)
    if '°C' in title:
        return 'C'
    elif '°F' in title:
        return 'F'
    # Fall back to looking for standalone unit letters (less reliable)
    # Use word boundaries to avoid matching "February" etc.
    import re
    if re.search(r'\d\s*C\b', title):  # Number followed by C
        return 'C'
    elif re.search(r'\d\s*F\b', title):  # Number followed by F
        return 'F'
    else:
        logger.warning(f"Could not determine temp unit from '{title}', defaulting to F")
        return 'F'


def parse_bracket_temps(title: str, bracket_type: BracketType) -> Tuple[float, float]:
    r"""Parse min and max temperatures from bracket title.

    Bug Fix #2: Fixed regex to handle range brackets correctly.
    The issue was that re.findall(r'-?\d+', "24-25°F") returns ['24', '-25']
    because the hyphen is parsed as a negative sign.

    Solution: Detect bracket type first, then use appropriate regex.
    For RANGE types, use r'(\d+)\s*[-–]\s*(\d+)' to capture the range.
    For LOWER_UNBOUNDED types, preserve negative signs like "-5°C or below".

    Args:
        title: Bracket title string
        bracket_type: Detected bracket type

    Returns:
        Tuple of (min_temp, max_temp)
    """
    if bracket_type == BracketType.RANGE:
        # For ranges like "24-25°F" or "8-9°C"
        # Use regex that captures two separate numbers with a hyphen between them
        match = re.search(r'(\d+)\s*[-–]\s*(\d+)', title)
        if match:
            min_temp = float(match.group(1))
            max_temp = float(match.group(2))
            return min_temp, max_temp
        else:
            logger.error(f"Could not parse RANGE bracket: {title}")
            raise ValueError(f"Invalid RANGE bracket format: {title}")

    elif bracket_type == BracketType.LOWER_UNBOUNDED:
        # For "7°C or below" or "-5°C or below"
        # Extract the number (with potential negative sign)
        match = re.search(r'(-?\d+)', title)
        if match:
            max_temp = float(match.group(1))
            return float('-inf'), max_temp
        else:
            logger.error(f"Could not parse LOWER_UNBOUNDED bracket: {title}")
            raise ValueError(f"Invalid LOWER_UNBOUNDED bracket format: {title}")

    elif bracket_type == BracketType.UPPER_UNBOUNDED:
        # For "34°F or higher" or "12°C or above"
        match = re.search(r'(-?\d+)', title)
        if match:
            min_temp = float(match.group(1))
            return min_temp, float('inf')
        else:
            logger.error(f"Could not parse UPPER_UNBOUNDED bracket: {title}")
            raise ValueError(f"Invalid UPPER_UNBOUNDED bracket format: {title}")

    elif bracket_type == BracketType.SINGLE_DEGREE:
        # For "8°C" or "75°F"
        match = re.search(r'(-?\d+)', title)
        if match:
            temp = float(match.group(1))
            return temp, temp
        else:
            logger.error(f"Could not parse SINGLE_DEGREE bracket: {title}")
            raise ValueError(f"Invalid SINGLE_DEGREE bracket format: {title}")

    else:
        raise ValueError(f"Unknown bracket type: {bracket_type}")


def parse_bracket(title: str, bracket_id: str = None, current_price: float = None, 
                  temp_unit_override: str = None) -> Bracket:
    """Parse bracket title into structured Bracket object.

    Main entry point for bracket parsing.

    Args:
        title: Bracket title string (e.g., "24-25°F", "7°C or below")
        bracket_id: Optional bracket identifier
        current_price: Optional current YES price
        temp_unit_override: Override temp unit from city config (preferred over parsing)

    Returns:
        Bracket object with parsed information
    """
    try:
        bracket_type = detect_bracket_type(title)
        min_temp, max_temp = parse_bracket_temps(title, bracket_type)
        
        # Use override from city config if provided, otherwise parse from title
        if temp_unit_override:
            temp_unit = temp_unit_override
        else:
            temp_unit = extract_temp_unit(title)

        bracket = Bracket(
            title=title,
            bracket_type=bracket_type,
            min_temp=min_temp,
            max_temp=max_temp,
            temp_unit=temp_unit,
            bracket_id=bracket_id,
            current_price=current_price
        )

        logger.debug(f"Parsed bracket: {title} -> {bracket_type.value}, {min_temp}-{max_temp}{temp_unit}")
        return bracket

    except Exception as e:
        logger.error(f"Failed to parse bracket '{title}': {e}")
        raise


# Test the parser
if __name__ == "__main__":
    test_cases = [
        "24-25°F",
        "8-9°C",
        "7°C or below",
        "-5°C or below",
        "34°F or higher",
        "12°C or above",
        "8°C",
        "75°F",
        "70-71°F",
    ]

    for test in test_cases:
        try:
            bracket = parse_bracket(test)
            min_c, max_c = bracket.to_celsius()
            print(f"{test:20s} -> {bracket.bracket_type.value:20s} "
                  f"[{bracket.min_temp}, {bracket.max_temp}] {bracket.temp_unit} "
                  f"= [{min_c:.1f}, {max_c:.1f}]°C")
        except Exception as e:
            print(f"{test:20s} -> ERROR: {e}")

"""Position sizing with half-Kelly."""

from loguru import logger

from ..core.models import Signal


def calculate_kelly_fraction(edge: float, win_prob: float) -> float:
    """Calculate Kelly fraction.

    Args:
        edge: Effective edge
        win_prob: Probability of winning

    Returns:
        Kelly fraction (0 to 1)
    """
    if win_prob <= 0:
        return 0.0
    
    # For high-confidence bets (win_prob near 1.0), use simplified Kelly
    # Kelly = edge when win probability is very high
    if win_prob >= 0.99:
        kelly = edge  # Size based on edge alone for near-certain outcomes
        return max(0.0, min(kelly, 1.0))

    # Kelly formula: f* = edge / variance
    # For binary outcomes: f* = (p * (1+b) - 1) / b
    # Where p = win_prob, b = odds
    # Simplified for edge: f* = edge / (1 - win_prob)

    variance = win_prob * (1 - win_prob)
    if variance == 0:
        return 0.0

    kelly = edge / variance

    # Clamp to reasonable range (never negative, max 100% of bankroll)
    # Negative kelly means negative edge - don't bet
    kelly = max(0.0, min(kelly, 1.0))

    return kelly


def size_position(signal: Signal, bankroll: float, current_exposure: float,
                  kelly_multiplier: float = 0.5, max_position: float = 100.0,
                  max_total_exposure: float = 500.0, max_bankroll_pct: float = 0.10) -> float:
    """Size position using half-Kelly with hard caps.

    Args:
        signal: Trading signal
        bankroll: Current bankroll
        current_exposure: Current total exposure
        kelly_multiplier: Multiplier for Kelly fraction (default 0.5 for half-Kelly)
        max_position: Maximum position size in USD (default $100)
        max_total_exposure: Maximum total exposure in USD (default $500)
        max_bankroll_pct: Maximum percentage of bankroll per trade (default 10%)

    Returns:
        Position size in USD
    """
    # Calculate base Kelly size
    if signal.direction == "BUY_YES":
        win_prob = signal.forecast_prob
    else:  # BUY_NO
        win_prob = 1 - signal.forecast_prob

    kelly_fraction = calculate_kelly_fraction(signal.effective_edge, win_prob)

    # Apply half-Kelly multiplier
    adjusted_kelly = kelly_fraction * kelly_multiplier

    # Calculate position size
    kelly_size = adjusted_kelly * bankroll

    # Apply constraints
    size = kelly_size

    # Constraint 1: Max position
    if size > max_position:
        logger.debug(f"Position capped by max_position: {size:.2f} -> {max_position:.2f}")
        size = max_position

    # Constraint 2: Max bankroll percentage
    max_bankroll_size = bankroll * max_bankroll_pct
    if size > max_bankroll_size:
        logger.debug(f"Position capped by max_bankroll_pct: {size:.2f} -> {max_bankroll_size:.2f}")
        size = max_bankroll_size

    # Constraint 3: Max total exposure
    available_exposure = max_total_exposure - current_exposure
    if size > available_exposure:
        logger.debug(f"Position capped by max_total_exposure: {size:.2f} -> {available_exposure:.2f}")
        size = available_exposure

    # Don't take positions smaller than $1
    if size < 1.0:
        size = 0.0

    logger.info(
        f"Position size for {signal.bracket_title} ({signal.direction}): ${size:.2f} | "
        f"P(bracket)={getattr(signal, 'forecast_prob', 0):.1%} | "
        f"edge={signal.effective_edge:.2%} | "
        f"kelly={kelly_fraction:.2%} | "
        f"sigma={getattr(signal, 'sigma_used', 0):.2f}\u00b0C"
    )

    return size

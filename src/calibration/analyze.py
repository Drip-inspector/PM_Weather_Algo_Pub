"""Analyze historical forecast errors and generate calibration.

Fits distributions to forecast errors and generates calibration.yaml
with city-specific, lead-time-specific uncertainty values.
"""

import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import yaml
from loguru import logger
from scipy import stats
from scipy.optimize import minimize_scalar

from .fetch_data import CalibrationDataFetcher


@dataclass
class CalibrationResult:
    """Calibration result for a city/lead-time combination."""
    city: str
    lead_days: int
    sigma: float
    bias: float
    distribution: str  # 'normal' or 't'
    df: Optional[int]  # degrees of freedom for t-distribution
    n_samples: int
    mae: float  # Mean absolute error
    rmse: float  # Root mean square error
    coverage_68: float  # % of actuals within ±1σ
    coverage_95: float  # % of actuals within ±2σ


def analyze_errors(dataset: List[Dict]) -> Dict[str, Dict[int, List[float]]]:
    """Group errors by city and lead time.
    
    Args:
        dataset: List of records from CalibrationDataFetcher.get_dataset()
        
    Returns:
        Dict of city -> lead_days -> list of errors
    """
    errors = defaultdict(lambda: defaultdict(list))
    
    for rec in dataset:
        city = rec["city"]
        lead_days = rec["lead_days"]
        error = rec["error"]
        errors[city][lead_days].append(error)
    
    return errors


def fit_normal(errors: List[float]) -> Tuple[float, float, float]:
    """Fit normal distribution to errors.
    
    Returns:
        (bias, sigma, aic)
    """
    errors = np.array(errors)
    bias = np.mean(errors)
    sigma = np.std(errors, ddof=1)
    
    # Calculate AIC
    n = len(errors)
    log_likelihood = np.sum(stats.norm.logpdf(errors, loc=bias, scale=sigma))
    k = 2  # 2 parameters (mean, std)
    aic = 2 * k - 2 * log_likelihood
    
    return bias, sigma, aic


def fit_t_distribution(errors: List[float]) -> Tuple[float, float, int, float]:
    """Fit Student's t-distribution to errors.
    
    Returns:
        (bias, sigma, df, aic)
    """
    errors = np.array(errors)
    
    # Fit t-distribution
    df, loc, scale = stats.t.fit(errors)
    
    # Round df to nearest integer (more interpretable)
    df = max(3, min(30, round(df)))
    
    # Refit with fixed df
    def neg_log_likelihood(params):
        loc, scale = params
        if scale <= 0:
            return np.inf
        return -np.sum(stats.t.logpdf(errors, df=df, loc=loc, scale=scale))
    
    from scipy.optimize import minimize
    result = minimize(neg_log_likelihood, [np.mean(errors), np.std(errors)], method='Nelder-Mead')
    loc, scale = result.x
    
    # Calculate AIC
    n = len(errors)
    log_likelihood = np.sum(stats.t.logpdf(errors, df=df, loc=loc, scale=scale))
    k = 3  # 3 parameters (df, loc, scale)
    aic = 2 * k - 2 * log_likelihood
    
    return loc, scale, df, aic


def calculate_coverage(errors: List[float], sigma: float, bias: float = 0) -> Tuple[float, float]:
    """Calculate what percentage of errors fall within ±1σ and ±2σ.
    
    Args:
        errors: List of forecast errors
        sigma: Standard deviation
        bias: Mean error (bias correction)
        
    Returns:
        (coverage_68, coverage_95) as decimals
    """
    errors = np.array(errors)
    adjusted = errors - bias  # Remove bias before checking coverage
    
    within_1sigma = np.sum(np.abs(adjusted) <= sigma) / len(errors)
    within_2sigma = np.sum(np.abs(adjusted) <= 2 * sigma) / len(errors)
    
    return within_1sigma, within_2sigma


def calibrate_city_lead(
    city: str, 
    lead_days: int, 
    errors: List[float]
) -> CalibrationResult:
    """Calibrate uncertainty for a specific city and lead time.
    
    Args:
        city: City name
        lead_days: Lead time in days
        errors: List of forecast errors (actual - forecast)
        
    Returns:
        CalibrationResult object
    """
    if len(errors) < 10:
        logger.warning(f"{city} lead={lead_days}d: Only {len(errors)} samples, using defaults")
        return CalibrationResult(
            city=city,
            lead_days=lead_days,
            sigma=2.5,  # Conservative default
            bias=0.0,
            distribution="normal",
            df=None,
            n_samples=len(errors),
            mae=np.nan,
            rmse=np.nan,
            coverage_68=np.nan,
            coverage_95=np.nan,
        )
    
    errors = np.array(errors)
    
    # Basic stats
    mae = np.mean(np.abs(errors))
    rmse = np.sqrt(np.mean(errors ** 2))
    
    # Fit both distributions
    bias_norm, sigma_norm, aic_norm = fit_normal(errors)
    bias_t, sigma_t, df_t, aic_t = fit_t_distribution(errors)
    
    # Select best distribution by AIC
    if aic_t < aic_norm - 2:  # t is meaningfully better
        distribution = "t"
        sigma = sigma_t
        bias = bias_t
        df = df_t
    else:  # Normal is good enough (simpler)
        distribution = "normal"
        sigma = sigma_norm
        bias = bias_norm
        df = None
    
    # Calculate coverage
    coverage_68, coverage_95 = calculate_coverage(errors, sigma, bias)
    
    return CalibrationResult(
        city=city,
        lead_days=lead_days,
        sigma=round(sigma, 2),
        bias=round(bias, 2),
        distribution=distribution,
        df=df,
        n_samples=len(errors),
        mae=round(mae, 2),
        rmse=round(rmse, 2),
        coverage_68=round(coverage_68, 3),
        coverage_95=round(coverage_95, 3),
    )


def run_calibration(dataset: List[Dict]) -> List[CalibrationResult]:
    """Run calibration on entire dataset.
    
    Args:
        dataset: Dataset from CalibrationDataFetcher.get_dataset()
        
    Returns:
        List of CalibrationResult objects
    """
    errors_by_city = analyze_errors(dataset)
    results = []
    
    for city in sorted(errors_by_city.keys()):
        for lead_days in [1, 2, 3]:
            city_errors = errors_by_city[city].get(lead_days, [])
            result = calibrate_city_lead(city, lead_days, city_errors)
            results.append(result)
            
            logger.info(
                f"{city} lead={lead_days}d: σ={result.sigma}°C, bias={result.bias}°C, "
                f"dist={result.distribution}, n={result.n_samples}, "
                f"coverage_68={result.coverage_68:.1%}"
            )
    
    return results


def validate_calibration(results: List[CalibrationResult]) -> List[str]:
    """Validate calibration results for sanity.
    
    Checks:
    - σ should increase with lead time (1d < 2d < 3d)
    - Coverage should be reasonable (0.6-0.8 for 68%, 0.9-0.99 for 95%)
    
    Returns:
        List of warning messages
    """
    warnings = []
    
    # Group by city
    by_city = defaultdict(list)
    for r in results:
        by_city[r.city].append(r)
    
    for city, city_results in by_city.items():
        city_results.sort(key=lambda x: x.lead_days)
        
        # Check σ increases with lead time
        sigmas = [r.sigma for r in city_results]
        if not (sigmas[0] <= sigmas[1] <= sigmas[2]):
            warnings.append(
                f"{city}: σ doesn't increase with lead time: "
                f"1d={sigmas[0]}, 2d={sigmas[1]}, 3d={sigmas[2]}"
            )
        
        # Check 68% coverage is reasonable
        for r in city_results:
            if not np.isnan(r.coverage_68):
                if r.coverage_68 < 0.55 or r.coverage_68 > 0.85:
                    warnings.append(
                        f"{city} lead={r.lead_days}d: 68% coverage is {r.coverage_68:.1%} "
                        f"(expected 55-85%)"
                    )
    
    return warnings


def _to_python(val):
    """Convert numpy types to native Python types."""
    if hasattr(val, 'item'):
        return val.item()
    return val


def generate_calibration_yaml(
    results: List[CalibrationResult],
    output_path: str = "config/calibration.yaml"
) -> str:
    """Generate calibration.yaml from results.
    
    Args:
        results: List of CalibrationResult objects
        output_path: Output file path
        
    Returns:
        Path to generated file
    """
    # Build structure
    calibration = {
        "metadata": {
            "generated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
            "description": "Calibrated uncertainty values from historical forecast errors",
            "data_days": results[0].n_samples if results else 0,
        },
        "cities": {}
    }
    
    # Group by city
    by_city = defaultdict(list)
    for r in results:
        by_city[r.city].append(r)
    
    for city in sorted(by_city.keys()):
        city_data = {}
        for r in sorted(by_city[city], key=lambda x: x.lead_days):
            lead_key = f"lead_{r.lead_days}d"
            city_data[lead_key] = {
                "sigma": _to_python(r.sigma),
                "bias": _to_python(r.bias),
                "distribution": r.distribution,
            }
            if r.df:
                city_data[lead_key]["df"] = int(r.df)
            city_data[lead_key]["n_samples"] = int(r.n_samples)
            city_data[lead_key]["coverage_68"] = _to_python(r.coverage_68)
            city_data[lead_key]["coverage_95"] = _to_python(r.coverage_95)
            city_data[lead_key]["mae"] = _to_python(r.mae)
            city_data[lead_key]["rmse"] = _to_python(r.rmse)
        
        calibration["cities"][city] = city_data
    
    # Write file
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    
    with open(output_path, "w") as f:
        yaml.dump(calibration, f, default_flow_style=False, sort_keys=False)
    
    logger.info(f"Calibration written to {output_path}")
    return str(output_path)


def main():
    """Run full calibration pipeline."""
    logger.info("Starting calibration analysis...")
    
    # Load data
    fetcher = CalibrationDataFetcher()
    dataset = fetcher.get_dataset()
    
    logger.info(f"Loaded {len(dataset)} records from database")
    
    if not dataset:
        logger.error("No data available. Run fetch_data.py first.")
        return
    
    # Run calibration
    results = run_calibration(dataset)
    
    # Validate
    warnings = validate_calibration(results)
    if warnings:
        logger.warning("Validation warnings:")
        for w in warnings:
            logger.warning(f"  - {w}")
    else:
        logger.info("✅ All validation checks passed")
    
    # Generate output
    output_path = generate_calibration_yaml(results)
    
    # Print summary
    print("\n" + "=" * 60)
    print("CALIBRATION SUMMARY")
    print("=" * 60)
    
    print("\nSigma by city and lead time (°C):")
    print("-" * 50)
    print(f"{'City':<15} {'1d':>8} {'2d':>8} {'3d':>8}")
    print("-" * 50)
    
    by_city = defaultdict(dict)
    for r in results:
        by_city[r.city][r.lead_days] = r.sigma
    
    for city in sorted(by_city.keys()):
        s1 = by_city[city].get(1, "-")
        s2 = by_city[city].get(2, "-")
        s3 = by_city[city].get(3, "-")
        print(f"{city:<15} {s1:>8} {s2:>8} {s3:>8}")
    
    print("-" * 50)
    print(f"\nOutput: {output_path}")
    
    if warnings:
        print(f"\nWARNING: {len(warnings)} validation warnings - review before using")


if __name__ == "__main__":
    main()

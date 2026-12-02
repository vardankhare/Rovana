"""
Transparent Fare Calculation and Passenger Allocation Engine for Rovana.
Includes mathematical reconciliation guaranteeing sum(shares) == total_pooled_fare.
"""

from typing import List, Dict, Any, Optional
from pydantic import BaseModel

class CabPricingTier(BaseModel):
    category: str       # Economy, Sedan, SUV
    name: str
    base_fare: float    # Base fee in INR (first 2 km)
    per_km_rate: float  # Rate per additional km
    per_minute_rate: float # Rate per minute
    platform_fee: float # Platform maintenance fee
    pool_discount_factor: float # Cab scale discount for pooled trips

PRICING_TIERS: Dict[str, CabPricingTier] = {
    "Mini": CabPricingTier(
        category="Mini",
        name="Rovana Compact (Hatchback)",
        base_fare=55.0,
        per_km_rate=14.5,
        per_minute_rate=1.2,
        platform_fee=12.0,
        pool_discount_factor=0.88
    ),
    "Sedan": CabPricingTier(
        category="Sedan",
        name="Rovana Prime (Sedan)",
        base_fare=70.0,
        per_km_rate=17.5,
        per_minute_rate=1.5,
        platform_fee=15.0,
        pool_discount_factor=0.85
    ),
    "SUV": CabPricingTier(
        category="SUV",
        name="Rovana XL (6-Seater SUV)",
        base_fare=110.0,
        per_km_rate=23.0,
        per_minute_rate=2.0,
        platform_fee=20.0,
        pool_discount_factor=0.82
    )
}

class PassengerFareBreakdown(BaseModel):
    passenger_id: str
    passenger_name: str
    solo_distance_km: float
    solo_duration_min: int
    solo_fare: int
    pooled_fare: int
    savings_amount: int
    savings_percentage: float
    detour_km: float
    allocation_ratio: float

class TripFareSummary(BaseModel):
    cab_category: str
    total_pooled_distance_km: float
    total_pooled_duration_min: int
    total_pooled_fare: int
    total_solo_sum: int
    total_group_savings: int
    average_savings_pct: float
    allocation_reconciled: bool
    fare_model_description: str
    passenger_breakdowns: List[PassengerFareBreakdown]
    currency_symbol: str = "₹"
    disclaimer: str = "Demo fare — no real payment will be collected."

def calculate_solo_fare(distance_km: float, duration_min: int, category: str = "Sedan") -> int:
    """Calculates unpooled solo trip fare for one passenger."""
    tier = PRICING_TIERS.get(category, PRICING_TIERS["Sedan"])
    chargeable_km = max(0.0, distance_km - 2.0)
    raw_fare = tier.base_fare + (chargeable_km * tier.per_km_rate) + (duration_min * tier.per_minute_rate) + tier.platform_fee
    return max(90, int(round(raw_fare)))

def calculate_pooled_fare_total(
    pooled_distance_km: float,
    pooled_duration_min: int,
    passenger_count: int,
    category: str = "Sedan"
) -> int:
    """Calculates total fare charged for the vehicle on the pooled route."""
    tier = PRICING_TIERS.get(category, PRICING_TIERS["Sedan"])
    chargeable_km = max(0.0, pooled_distance_km - 2.0)
    # Base meter for vehicle
    vehicle_meter = (
        tier.base_fare +
        (chargeable_km * tier.per_km_rate) +
        (pooled_duration_min * tier.per_minute_rate) +
        tier.platform_fee
    )
    # Shared pooling efficiency rate
    # If 2 passengers, pooling discount applies
    efficiency = max(0.70, min(1.0, 1.0 - (0.08 * (passenger_count - 1))))
    total_fare = vehicle_meter * efficiency * tier.pool_discount_factor
    return max(120, int(round(total_fare)))

def calculate_fare_allocation(
    passengers: List[Dict[str, Any]],
    pooled_distance_km: float,
    pooled_duration_min: int,
    category: str = "Sedan"
) -> TripFareSummary:
    """
    Transparently allocates pooled vehicle fare between co-passengers.
    Ensures mathematical reconciliation: sum(pooled_fare) == total_pooled_fare.
    """
    tier = PRICING_TIERS.get(category, PRICING_TIERS["Sedan"])
    n = len(passengers)
    if n == 0:
        raise ValueError("Cannot calculate fare for zero passengers.")

    # 1. Compute solo fares for each passenger
    solo_fares: List[int] = []
    for p in passengers:
        solo_dist = float(p.get("solo_distance_km", 10.0))
        solo_dur = int(p.get("solo_duration_min", 25))
        solo_f = calculate_solo_fare(solo_dist, solo_dur, category)
        solo_fares.append(solo_f)

    total_solo_sum = sum(solo_fares)

    # 2. Compute total pooled fare for the shared cab
    total_pooled_fare = calculate_pooled_fare_total(
        pooled_distance_km, pooled_duration_min, n, category
    )

    # Ensure pooled fare is always noticeably cheaper than sum of solo fares
    if total_pooled_fare >= total_solo_sum:
        total_pooled_fare = int(round(total_solo_sum * 0.65))

    # 3. Proportional weight calculation based on solo fare contribution
    # Passenger with longer distance pays a higher, but fair proportion.
    # Also adjust slightly for detour inconvenience (detour rebate of 4% if detour > 1.5km).
    raw_weights = []
    for i, p in enumerate(passengers):
        detour = float(p.get("detour_km", 0.0))
        base_w = solo_fares[i] / total_solo_sum
        detour_penalty = min(0.06, (detour / 20.0))
        adj_w = max(0.1, base_w - detour_penalty)
        raw_weights.append(adj_w)

    sum_raw_w = sum(raw_weights)
    norm_weights = [w / sum_raw_w for w in raw_weights]

    # 4. Preliminary integer share allocation
    allocated_shares: List[int] = []
    for w in norm_weights:
        share = int(round(total_pooled_fare * w))
        allocated_shares.append(share)

    # 5. RECONCILIATION: Ensure exact match to total_pooled_fare
    diff = total_pooled_fare - sum(allocated_shares)
    if diff != 0:
        # Reconcile on the passenger with highest solo fare to minimize percentage impact
        max_idx = solo_fares.index(max(solo_fares))
        allocated_shares[max_idx] += diff

    # 6. Verify mathematical reconciliation invariant
    reconciled = (sum(allocated_shares) == total_pooled_fare)

    # 7. Construct passenger breakdowns
    breakdowns: List[PassengerFareBreakdown] = []
    for i, p in enumerate(passengers):
        p_id = p.get("passenger_id", f"P{i+1}")
        p_name = p.get("passenger_name", f"Passenger {i+1}")
        s_dist = float(p.get("solo_distance_km", 10.0))
        s_dur = int(p.get("solo_duration_min", 25))
        p_fare = allocated_shares[i]
        s_fare = solo_fares[i]
        savings = max(0, s_fare - p_fare)
        sav_pct = round((savings / s_fare) * 100, 1) if s_fare > 0 else 0.0
        detour = float(p.get("detour_km", 0.0))

        breakdowns.append(PassengerFareBreakdown(
            passenger_id=p_id,
            passenger_name=p_name,
            solo_distance_km=s_dist,
            solo_duration_min=s_dur,
            solo_fare=s_fare,
            pooled_fare=p_fare,
            savings_amount=savings,
            savings_percentage=sav_pct,
            detour_km=detour,
            allocation_ratio=round(norm_weights[i], 3)
        ))

    total_group_savings = total_solo_sum - total_pooled_fare
    avg_sav_pct = round((total_group_savings / total_solo_sum) * 100, 1) if total_solo_sum > 0 else 0.0

    return TripFareSummary(
        cab_category=category,
        total_pooled_distance_km=round(pooled_distance_km, 1),
        total_pooled_duration_min=pooled_duration_min,
        total_pooled_fare=total_pooled_fare,
        total_solo_sum=total_solo_sum,
        total_group_savings=total_group_savings,
        average_savings_pct=avg_sav_pct,
        allocation_reconciled=reconciled,
        fare_model_description=(
            "Distance & Detour-Weighted Proportional Allocation: "
            "Individual fare is calculated by allocating the discounted vehicle meter "
            "proportionally to each passenger's unshared trip distance, with a rebate for route detours. "
            "Zero surge pricing applied for pooled journeys."
        ),
        passenger_breakdowns=breakdowns
    )

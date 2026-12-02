"""Record per-bin clean-air baseline calibration from measured ADC readings."""

import argparse
import sys

from app.config import get_settings
from app.database import create_db_engine, create_session_factory, init_db
from app.services.calibration import compute_baseline_from_readings, save_bin_calibration


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Calibrate a bin's clean-air baseline ADC using median of readings."
    )
    parser.add_argument("--bin-id", required=True, help="Target bin ID (e.g. BIN_01)")
    parser.add_argument(
        "--mq-type",
        required=True,
        help="Confirmed MQ sensor model (e.g. MQ135, MQ2)",
    )
    parser.add_argument(
        "--readings",
        nargs="+",
        type=float,
        required=True,
        help="Stable clean-air raw ADC readings (space-separated)",
    )
    parser.add_argument(
        "--direction",
        type=int,
        choices=[1, -1],
        default=1,
        help="Gas response direction (+1 or -1)",
    )
    parser.add_argument("--empty-distance-cm", type=float, default=None)
    parser.add_argument("--full-distance-cm", type=float, default=None)
    args = parser.parse_args()

    try:
        baseline = compute_baseline_from_readings(args.readings)
    except ValueError as exc:
        print(f"Invalid readings: {exc}", file=sys.stderr)
        return 1

    settings = get_settings()
    eng = create_db_engine(settings.database_url)
    sf = create_session_factory(eng)
    init_db(eng, sf)
    try:
        with sf() as session:
            cal = save_bin_calibration(
                session,
                args.bin_id,
                mq_type=args.mq_type,
                baseline_adc=baseline,
                direction=args.direction,
                empty_distance_cm=args.empty_distance_cm,
                full_distance_cm=args.full_distance_cm,
            )
            print(
                f"Calibrated {cal.bin_id}: mq_type={cal.mq_type} "
                f"(confirmed={cal.mq_type_confirmed}), baseline_adc={cal.baseline_adc}, "
                f"direction={cal.direction}"
            )
    finally:
        eng.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

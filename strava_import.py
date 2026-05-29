import csv
import gzip
import json
import shutil
import sys
import tempfile
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from datetime import datetime
from collections import defaultdict, Counter

NS = {"tcx": "http://www.garmin.com/xmlschemas/TrainingCenterDatabase/v2"}

RUN_ACTIVITY_TYPES = {"Run", "Trail Run", "Virtual Run", "Race"}


def print_progress(label, current, total, width=40):
    percent = current / total if total else 1
    filled = int(width * percent)
    bar = "#" * filled + "-" * (width - filled)

    print(
        f"\r{label:<38} [{bar}] {current}/{total} ({percent * 100:5.1f}%)",
        end="",
        flush=True
    )

    if current >= total:
        print()


def pace_to_string(pace_min_km):
    if pace_min_km is None:
        return None

    minutes = int(pace_min_km)
    seconds = round((pace_min_km - minutes) * 60)

    if seconds == 60:
        minutes += 1
        seconds = 0

    return f"{minutes}:{seconds:02d}"


def safe_float(value):
    if value is None:
        return None

    value = str(value).strip().replace(",", ".")

    if value == "":
        return None

    try:
        return float(value)
    except ValueError:
        return None


def safe_int(value):
    number = safe_float(value)
    if number is None:
        return None
    return round(number)


def is_running_activity(activity):
    return activity.get("activity_type") in RUN_ACTIVITY_TYPES


def safe_extract_zip(zip_path: Path, extract_dir: Path):
    extract_dir.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(zip_path, "r") as z:
        members = z.infolist()
        total = len(members)

        for index, member in enumerate(members, start=1):
            print_progress("Rozpakowywanie ZIP", index, total)

            member_path = extract_dir / member.filename
            resolved_member_path = member_path.resolve()
            resolved_extract_dir = extract_dir.resolve()

            if not str(resolved_member_path).startswith(str(resolved_extract_dir)):
                raise ValueError(f"Niebezpieczna ścieżka w ZIP: {member.filename}")

            if member.is_dir():
                resolved_member_path.mkdir(parents=True, exist_ok=True)
                continue

            resolved_member_path.parent.mkdir(parents=True, exist_ok=True)

            with z.open(member, "r") as source, open(resolved_member_path, "wb") as target:
                shutil.copyfileobj(source, target)


def find_strava_root(base_dir: Path):
    for csv_path in base_dir.rglob("activities.csv"):
        candidate = csv_path.parent

        if (candidate / "activities").exists():
            return candidate

    if (base_dir / "activities.csv").exists():
        return base_dir

    return None


def resolve_input_source(input_path: Path):
    if input_path.is_file() and input_path.suffix.lower() == ".zip":
        temp_dir = tempfile.TemporaryDirectory(prefix="strava_export_")
        extract_dir = Path(temp_dir.name)

        safe_extract_zip(input_path, extract_dir)

        strava_root = find_strava_root(extract_dir)

        if not strava_root:
            temp_dir.cleanup()
            raise FileNotFoundError(
                "W ZIP nie znaleziono pliku activities.csv oraz katalogu activities."
            )

        return {
            "mode": "plik ZIP",
            "activities_dir": strava_root,
            "temp_dir": temp_dir,
            "input_source": input_path
        }

    if input_path.is_dir():
        return {
            "mode": "katalog",
            "activities_dir": input_path,
            "temp_dir": None,
            "input_source": input_path
        }

    raise FileNotFoundError(f"Nie znaleziono pliku ZIP ani katalogu: {input_path}")


def parse_tcx_gz(path: Path):
    with gzip.open(path, "rt", encoding="utf-8", errors="ignore") as f:
        content = f.read()

    xml_start = content.find("<?xml")
    if xml_start > 0:
        content = content[xml_start:]

    root = ET.fromstring(content)

    laps = root.findall(".//tcx:Lap", NS)
    trackpoints = root.findall(".//tcx:Trackpoint", NS)

    total_distance_m = 0.0
    total_time_s = 0.0
    hr_values = []
    altitudes = []
    first_time = None

    for lap in laps:
        dist = lap.find("tcx:DistanceMeters", NS)
        time = lap.find("tcx:TotalTimeSeconds", NS)

        dist_value = safe_float(dist.text if dist is not None else None)
        time_value = safe_float(time.text if time is not None else None)

        if dist_value is not None:
            total_distance_m += dist_value

        if time_value is not None:
            total_time_s += time_value

    for tp in trackpoints:
        time_node = tp.find("tcx:Time", NS)
        hr = tp.find(".//tcx:HeartRateBpm/tcx:Value", NS)
        alt = tp.find("tcx:AltitudeMeters", NS)

        if first_time is None and time_node is not None and time_node.text:
            first_time = time_node.text

        hr_value = safe_int(hr.text if hr is not None else None)
        if hr_value is not None:
            hr_values.append(hr_value)

        alt_value = safe_float(alt.text if alt is not None else None)
        if alt_value is not None:
            altitudes.append(alt_value)

    elevation_gain = 0.0
    for prev, curr in zip(altitudes, altitudes[1:]):
        diff = curr - prev
        if diff > 0:
            elevation_gain += diff

    distance_km = total_distance_m / 1000 if total_distance_m else 0
    duration_min = total_time_s / 60 if total_time_s else 0

    pace_min_km = None
    if distance_km > 0:
        pace_min_km = duration_min / distance_km

    activity_date = None
    if first_time:
        try:
            activity_date = datetime.fromisoformat(
                first_time.replace("Z", "+00:00")
            ).date().isoformat()
        except Exception:
            activity_date = None

    pace_value = round(pace_min_km, 2) if pace_min_km else None

    return {
        "file": path.name,
        "date": activity_date,
        "activity_type": None,
        "activity_name": None,
        "distance_km": round(distance_km, 2),
        "distance_source_unit": "tcx_distance_meters",
        "duration_min": round(duration_min, 1),
        "duration_source_unit": "tcx_seconds",
        "pace_min_km": pace_value,
        "pace_text": pace_to_string(pace_min_km),
        "avg_hr": round(sum(hr_values) / len(hr_values), 1) if hr_values else None,
        "max_hr": max(hr_values) if hr_values else None,
        "elevation_gain_m": round(elevation_gain, 0),
        "trackpoints": len(trackpoints),
        "source": "tcx",
        "details_available": True,
        "csv_matched": False
    }


def load_activities_csv(path: Path):
    if not path.exists():
        print_progress("Wczytywanie CSV", 1, 1)
        return []

    with open(path, newline="", encoding="utf-8", errors="ignore") as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    print_progress("Wczytywanie CSV", 1, 1)
    return rows


def detect_column(columns, candidates):
    normalized = {c.lower().strip(): c for c in columns}

    for candidate in candidates:
        candidate_lower = candidate.lower().strip()
        if candidate_lower in normalized:
            return normalized[candidate_lower]

    for column in columns:
        column_lower = column.lower().strip()
        for candidate in candidates:
            if candidate.lower().strip() in column_lower:
                return column

    return None


def get_csv_schema(rows):
    if not rows:
        return {"columns": []}

    columns = list(rows[0].keys())

    return {
        "columns": columns,
        "activity_type_column": detect_column(columns, ["Activity Type", "Type", "Sport", "Workout Type"]),
        "activity_date_column": detect_column(columns, ["Activity Date", "Date", "Start Date", "Begin Timestamp"]),
        "activity_name_column": detect_column(columns, ["Activity Name", "Name", "Title"]),
        "filename_column": detect_column(columns, ["Filename", "File Name", "Activity Filename"]),
        "distance_column": detect_column(columns, ["Distance", "Distance.1", "Distance (m)", "Distance (meters)"]),
        "elapsed_time_column": detect_column(columns, ["Elapsed Time", "Moving Time", "Time"]),
        "elevation_column": detect_column(columns, ["Elevation Gain", "Elevation", "Total Elevation Gain"]),
        "average_hr_column": detect_column(columns, ["Average Heart Rate", "Avg HR", "Average HR"]),
        "max_hr_column": detect_column(columns, ["Max Heart Rate", "Maximum Heart Rate", "Max HR"])
    }


def parse_csv_date(value):
    if not value:
        return None

    value = str(value).strip()

    formats = [
        "%b %d, %Y, %I:%M:%S %p",
        "%b %d, %Y, %H:%M:%S",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d",
        "%d.%m.%Y %H:%M:%S",
        "%d.%m.%Y",
    ]

    for fmt in formats:
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            pass

    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date().isoformat()
    except Exception:
        return None


def normalize_filename(value):
    if not value:
        return None

    value = str(value).strip()

    if value == "":
        return None

    return Path(value).name


def build_csv_diagnostics(rows, schema):
    activity_type_column = schema.get("activity_type_column")
    filename_column = schema.get("filename_column")

    type_counter = Counter()
    filenames = []

    total = len(rows)

    for index, row in enumerate(rows, start=1):
        print_progress("Diagnostyka CSV", index, total)

        if activity_type_column:
            activity_type = row.get(activity_type_column, "").strip()
            if activity_type:
                type_counter[activity_type] += 1

        if filename_column:
            filename = normalize_filename(row.get(filename_column))
            if filename:
                filenames.append(filename)

    return {
        "rows_count": len(rows),
        "columns": schema.get("columns", []),
        "detected_columns": {
            "activity_type_column": activity_type_column,
            "activity_date_column": schema.get("activity_date_column"),
            "activity_name_column": schema.get("activity_name_column"),
            "filename_column": filename_column,
            "distance_column": schema.get("distance_column"),
            "elapsed_time_column": schema.get("elapsed_time_column"),
            "elevation_column": schema.get("elevation_column"),
            "average_hr_column": schema.get("average_hr_column"),
            "max_hr_column": schema.get("max_hr_column"),
        },
        "activity_types": dict(type_counter.most_common()),
        "csv_filenames_count": len(filenames),
        "csv_filenames_sample": filenames[:20]
    }


def parse_csv_activity(row, schema):
    filename_column = schema.get("filename_column")
    type_column = schema.get("activity_type_column")
    date_column = schema.get("activity_date_column")
    name_column = schema.get("activity_name_column")
    distance_column = schema.get("distance_column")
    elapsed_time_column = schema.get("elapsed_time_column")
    elevation_column = schema.get("elevation_column")
    avg_hr_column = schema.get("average_hr_column")
    max_hr_column = schema.get("max_hr_column")

    filename = normalize_filename(row.get(filename_column)) if filename_column else None
    activity_date = parse_csv_date(row.get(date_column)) if date_column else None

    distance_raw_m = safe_float(row.get(distance_column)) if distance_column else None
    elapsed_raw_s = safe_float(row.get(elapsed_time_column)) if elapsed_time_column else None
    elevation_raw_m = safe_float(row.get(elevation_column)) if elevation_column else None
    avg_hr_raw = safe_float(row.get(avg_hr_column)) if avg_hr_column else None
    max_hr_raw = safe_float(row.get(max_hr_column)) if max_hr_column else None

    distance_km = distance_raw_m / 1000 if distance_raw_m is not None else 0
    duration_min = elapsed_raw_s / 60 if elapsed_raw_s is not None else 0

    pace_min_km = None
    if distance_km and distance_km > 0:
        pace_min_km = duration_min / distance_km

    pace_value = round(pace_min_km, 2) if pace_min_km else None

    return {
        "file": filename,
        "date": activity_date,
        "activity_type": row.get(type_column) if type_column else None,
        "activity_name": row.get(name_column) if name_column else None,
        "distance_km": round(distance_km, 2),
        "distance_source_unit": "csv_meters",
        "duration_min": round(duration_min, 1),
        "duration_source_unit": "csv_seconds",
        "pace_min_km": pace_value,
        "pace_text": pace_to_string(pace_min_km),
        "avg_hr": round(avg_hr_raw, 1) if avg_hr_raw is not None else None,
        "max_hr": round(max_hr_raw) if max_hr_raw is not None else None,
        "elevation_gain_m": round(elevation_raw_m, 0) if elevation_raw_m is not None else None,
        "trackpoints": 0,
        "source": "csv",
        "details_available": False,
        "csv_matched": True
    }


def enrich_tcx_with_csv(parsed_activities, csv_rows, schema):
    filename_column = schema.get("filename_column")
    type_column = schema.get("activity_type_column")
    date_column = schema.get("activity_date_column")
    name_column = schema.get("activity_name_column")

    if not filename_column:
        return parsed_activities

    csv_by_filename = {}

    for index, row in enumerate(csv_rows, start=1):
        print_progress("Indeksowanie CSV po pliku", index, len(csv_rows))

        filename = normalize_filename(row.get(filename_column))
        if filename:
            csv_by_filename[filename] = row

    enriched = []

    for index, activity in enumerate(parsed_activities, start=1):
        print_progress("Łączenie TCX z CSV", index, len(parsed_activities))

        item = dict(activity)
        file_name = item.get("file")
        csv_row = csv_by_filename.get(file_name)

        if csv_row:
            item["csv_matched"] = True
            item["activity_type"] = csv_row.get(type_column) if type_column else None
            item["activity_name"] = csv_row.get(name_column) if name_column else None

            csv_date = parse_csv_date(csv_row.get(date_column)) if date_column else None
            if csv_date and not item.get("date"):
                item["date"] = csv_date

        enriched.append(item)

    return enriched


def add_csv_only_activities(parsed, csv_rows, schema):
    filename_column = schema.get("filename_column")

    if not filename_column:
        return parsed, []

    parsed_filenames = {
        activity.get("file")
        for activity in parsed
        if activity.get("file")
    }

    csv_only = []

    for index, row in enumerate(csv_rows, start=1):
        print_progress("Dodawanie CSV-only", index, len(csv_rows))

        filename = normalize_filename(row.get(filename_column))

        if not filename:
            continue

        if filename not in parsed_filenames:
            csv_only.append(parse_csv_activity(row, schema))

    return parsed + csv_only, csv_only


def week_key(date: datetime):
    year, week, _ = date.isocalendar()
    return f"{year}-W{week:02d}"


def create_weekly_summary(activities, label):
    weekly = defaultdict(lambda: {
        "activities": 0,
        "distance_km": 0.0,
        "duration_min": 0.0,
        "elevation_gain_m": 0.0,
        "avg_hr_values": [],
        "longest_activity_km": 0.0
    })

    total = len(activities)

    for index, item in enumerate(activities, start=1):
        print_progress(label, index, total)

        activity_date = item.get("date")

        if not activity_date:
            continue

        try:
            date = datetime.fromisoformat(activity_date)
        except Exception:
            continue

        wk = week_key(date)

        distance = item.get("distance_km") or 0
        duration = item.get("duration_min") or 0
        elevation = item.get("elevation_gain_m") or 0

        weekly[wk]["activities"] += 1
        weekly[wk]["distance_km"] += distance
        weekly[wk]["duration_min"] += duration
        weekly[wk]["elevation_gain_m"] += elevation
        weekly[wk]["longest_activity_km"] = max(
            weekly[wk]["longest_activity_km"],
            distance
        )

        if item.get("avg_hr") is not None:
            weekly[wk]["avg_hr_values"].append(item["avg_hr"])

    weekly_summary = []
    weeks = sorted(weekly.items())

    for index, (wk, data) in enumerate(weeks, start=1):
        print_progress(f"Agregacja {label}", index, len(weeks))

        avg_hr = None
        if data["avg_hr_values"]:
            avg_hr = round(sum(data["avg_hr_values"]) / len(data["avg_hr_values"]), 1)

        avg_pace = None
        if data["distance_km"] > 0:
            avg_pace = data["duration_min"] / data["distance_km"]

        weekly_summary.append({
            "week": wk,
            "activities": data["activities"],
            "distance_km": round(data["distance_km"], 2),
            "duration_h": round(data["duration_min"] / 60, 2),
            "elevation_gain_m": round(data["elevation_gain_m"], 0),
            "longest_activity_km": round(data["longest_activity_km"], 2),
            "avg_pace_min_km": round(avg_pace, 2) if avg_pace else None,
            "avg_pace_text": pace_to_string(avg_pace),
            "avg_hr": avg_hr
        })

    return weekly_summary


def save_weekly_csv(path: Path, weekly_summary):
    fieldnames = [
        "week",
        "activities",
        "distance_km",
        "duration_h",
        "elevation_gain_m",
        "longest_activity_km",
        "avg_pace_min_km",
        "avg_pace_text",
        "avg_hr"
    ]

    print_progress(f"Zapis {path.name}", 0, 1)

    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(weekly_summary)

    print_progress(f"Zapis {path.name}", 1, 1)


def create_missing_files_report(csv_rows, schema, available_files):
    filename_column = schema.get("filename_column")
    type_column = schema.get("activity_type_column")
    date_column = schema.get("activity_date_column")
    name_column = schema.get("activity_name_column")

    if not filename_column:
        return {
            "enabled": False,
            "reason": "Nie wykryto kolumny z nazwą pliku w activities.csv.",
            "missing_count": None,
            "missing_sample": []
        }

    existing_names = {file.name for file in available_files}
    missing = []

    for index, row in enumerate(csv_rows, start=1):
        print_progress("Raport brakujących plików", index, len(csv_rows))

        filename = normalize_filename(row.get(filename_column))

        if not filename:
            continue

        if filename not in existing_names:
            missing.append({
                "filename": filename,
                "activity_type": row.get(type_column) if type_column else None,
                "activity_name": row.get(name_column) if name_column else None,
                "date": parse_csv_date(row.get(date_column)) if date_column else None
            })

    return {
        "enabled": True,
        "missing_count": len(missing),
        "missing_sample": missing[:50]
    }


def count_by_source(activities):
    counter = Counter()

    for index, activity in enumerate(activities, start=1):
        print_progress("Liczenie źródeł danych", index, len(activities))
        counter[activity.get("source") or "unknown"] += 1

    return dict(counter)


def save_json_with_progress(path: Path, data, label):
    print_progress(label, 0, 1)

    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    print_progress(label, 1, 1)


def process_strava_data(activities_dir: Path, mode: str, input_source: Path):
    if not activities_dir.exists():
        print(f"Nie znaleziono katalogu danych: {activities_dir}")
        sys.exit(1)

    activities_csv_path = activities_dir / "activities.csv"
    activities_files_dir = activities_dir / "activities"

    if not activities_files_dir.exists():
        print(f"Nie znaleziono katalogu aktywności: {activities_files_dir}")
        sys.exit(1)

    output_dir = Path("output")
    output_dir.mkdir(exist_ok=True)

    runner_summary_path = output_dir / "runner_summary.json"
    weekly_running_summary_path = output_dir / "weekly_running_summary.csv"
    weekly_all_summary_path = output_dir / "weekly_all_activities_summary.csv"
    diagnostics_path = output_dir / "strava_diagnostics.json"

    print("Import danych ze Stravy")
    print("=======================")
    print(f"Tryb:                {mode}")
    print(f"Źródło wejściowe:    {input_source}")
    print(f"Katalog danych:      {activities_dir}")
    print(f"Katalog aktywności:  {activities_files_dir}")
    print(f"Plik CSV:            {activities_csv_path}")
    print(f"Katalog wyniku:      {output_dir}")
    print()

    all_gz_files = sorted(activities_files_dir.glob("*.gz"))
    tcx_files = sorted(activities_files_dir.glob("*.tcx.gz"))
    fit_files = sorted(activities_files_dir.glob("*.fit.gz"))

    print(f"Znaleziono wszystkich plików .gz: {len(all_gz_files)}")
    print(f"Znaleziono plików TCX.GZ:         {len(tcx_files)}")
    print(f"Znaleziono plików FIT.GZ:         {len(fit_files)}")
    print()

    print("Etapy przetwarzania")
    print("===================")

    activities_csv = load_activities_csv(activities_csv_path)
    csv_schema = get_csv_schema(activities_csv)
    csv_diagnostics = build_csv_diagnostics(activities_csv, csv_schema)

    parsed = []
    errors = []

    for index, file in enumerate(tcx_files, start=1):
        print_progress("Parsowanie TCX", index, len(tcx_files))

        try:
            parsed.append(parse_tcx_gz(file))
        except Exception as e:
            errors.append({
                "file": file.name,
                "error": str(e)
            })

    parsed = enrich_tcx_with_csv(parsed, activities_csv, csv_schema)
    parsed, csv_only = add_csv_only_activities(parsed, activities_csv, csv_schema)

    running_activities = [
        activity for activity in parsed
        if is_running_activity(activity)
    ]

    total_km_all = 0
    total_min_all = 0

    for index, activity in enumerate(parsed, start=1):
        print_progress("Liczenie sum wszystkich", index, len(parsed))
        total_km_all += activity.get("distance_km") or 0
        total_min_all += activity.get("duration_min") or 0

    total_km_running = 0
    total_min_running = 0

    for index, activity in enumerate(running_activities, start=1):
        print_progress("Liczenie sum biegowych", index, len(running_activities))
        total_km_running += activity.get("distance_km") or 0
        total_min_running += activity.get("duration_min") or 0

    weekly_running_summary = create_weekly_summary(
        running_activities,
        "Tworzenie tygodni biegowych"
    )

    weekly_all_summary = create_weekly_summary(
        parsed,
        "Tworzenie tygodni wszystkich"
    )

    missing_files_report = create_missing_files_report(
        activities_csv,
        csv_schema,
        all_gz_files
    )

    source_counts = count_by_source(parsed)

    avg_pace_all = total_min_all / total_km_all if total_km_all > 0 else None
    avg_pace_running = total_min_running / total_km_running if total_km_running > 0 else None

    diagnostics = {
        "source": str(input_source),
        "resolved_activities_dir": str(activities_dir),
        "input_mode": mode,
        "activities_csv_found": activities_csv_path.exists(),
        "activities_csv": csv_diagnostics,
        "all_gz_files_count": len(all_gz_files),
        "tcx_files_count": len(tcx_files),
        "fit_files_count": len(fit_files),
        "parsed_tcx_files_count": source_counts.get("tcx", 0),
        "csv_only_activities_count": len(csv_only),
        "parsed_activities_total": len(parsed),
        "running_activities_count": len(running_activities),
        "errors_count": len(errors),
        "errors_sample": errors[:20],
        "missing_files_report": missing_files_report,
        "csv_only_sample": csv_only[:20],
        "distance_policy": {
            "csv_distance": "always_treated_as_meters_and_converted_to_km",
            "tcx_distance": "DistanceMeters_converted_to_km"
        }
    }

    result = {
        "source": str(input_source),
        "resolved_activities_dir": str(activities_dir),
        "input_mode": mode,
        "activities_csv_found": activities_csv_path.exists(),
        "activities_csv_rows": len(activities_csv),
        "all_gz_files_count": len(all_gz_files),
        "tcx_files_count": len(tcx_files),
        "fit_files_count": len(fit_files),
        "parsed_files_count": len(parsed),
        "parsed_tcx_files_count": source_counts.get("tcx", 0),
        "csv_only_activities_count": len(csv_only),
        "running_activities_count": len(running_activities),
        "errors_count": len(errors),
        "distance_policy": {
            "csv_distance": "meters_converted_to_kilometers",
            "tcx_distance": "meters_converted_to_kilometers"
        },
        "summary": {
            "all_activities": {
                "total_distance_km": round(total_km_all, 2),
                "total_duration_h": round(total_min_all / 60, 2),
                "avg_distance_per_activity_km": round(total_km_all / len(parsed), 2) if parsed else 0,
                "avg_duration_per_activity_min": round(total_min_all / len(parsed), 1) if parsed else 0,
                "avg_pace_min_km": round(avg_pace_all, 2) if avg_pace_all else None,
                "avg_pace_text": pace_to_string(avg_pace_all),
            },
            "running_only": {
                "total_distance_km": round(total_km_running, 2),
                "total_duration_h": round(total_min_running / 60, 2),
                "avg_distance_per_activity_km": round(total_km_running / len(running_activities), 2) if running_activities else 0,
                "avg_duration_per_activity_min": round(total_min_running / len(running_activities), 1) if running_activities else 0,
                "avg_pace_min_km": round(avg_pace_running, 2) if avg_pace_running else None,
                "avg_pace_text": pace_to_string(avg_pace_running),
            }
        },
        "weekly_summary": weekly_running_summary,
        "weekly_running_summary": weekly_running_summary,
        "weekly_all_activities_summary": weekly_all_summary,
        "activities": parsed,
        "errors": errors
    }

    save_json_with_progress(runner_summary_path, result, "Zapis runner_summary.json")
    save_weekly_csv(weekly_running_summary_path, weekly_running_summary)
    save_weekly_csv(weekly_all_summary_path, weekly_all_summary)
    save_json_with_progress(diagnostics_path, diagnostics, "Zapis diagnostyki")

    print()
    print("Gotowe.")
    print(f"Aktywności z TCX:              {source_counts.get('tcx', 0)}")
    print(f"Aktywności dodane tylko z CSV: {len(csv_only)}")
    print(f"Aktywności łącznie:            {len(parsed)}")
    print(f"Aktywności biegowe:            {len(running_activities)}")
    print(f"Błędy TCX:                     {len(errors)}")
    print(f"Dystans łączny wszystkich:     {round(total_km_all, 2)} km")
    print(f"Dystans łączny biegowy:        {round(total_km_running, 2)} km")
    print(f"Średnie tempo biegowe:         {pace_to_string(avg_pace_running)}/km")
    print()

    print(f"Zapisano: {runner_summary_path}")
    print(f"Zapisano: {weekly_running_summary_path}")
    print(f"Zapisano: {weekly_all_summary_path}")
    print(f"Zapisano: {diagnostics_path}")

    if errors:
        print()
        print("Pierwsze błędy:")
        for err in errors[:10]:
            print(f"- {err['file']}: {err['error']}")


def main():
    if len(sys.argv) < 2:
        print()
        print("ERROR: No Strava export ZIP file was provided.")
        print()
        print("Usage:")
        print("  python strava_import.py <strava_export.zip>")
        print()
        print("Example:")
        print("  python strava_import.py ~/Downloads/strava_export.zip")
        print()
        sys.exit(1)

    input_path = Path(sys.argv[1])

    if not input_path.exists():
        print()
        print(f"ERROR: File not found: {input_path}")
        print()
        sys.exit(1)

    if not input_path.is_file():
        print()
        print(f"ERROR: The specified path is not a file: {input_path}")
        print()
        sys.exit(1)

    if input_path.suffix.lower() != ".zip":
        print()
        print(
            f"ERROR: Expected a Strava export ZIP file, "
            f"but received: {input_path.name}"
        )
        print()
        sys.exit(1)

    source = None

    try:
        source = resolve_input_source(input_path)

        process_strava_data(
            activities_dir=source["activities_dir"],
            mode=source["mode"],
            input_source=source["input_source"]
        )

    finally:
        if source and source.get("temp_dir"):
            source["temp_dir"].cleanup()


if __name__ == "__main__":
    main()

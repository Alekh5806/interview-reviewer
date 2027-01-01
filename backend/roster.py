"""Local-only enrollment lookup. Hosted login uses OpenID Connect."""
from datetime import date, datetime
import openpyxl


def normalize_excel_dob(value):
    """
    Converts Excel DOB values into a standard date object.

    Supports:
    1. Excel datetime values
    2. Python date values
    3. DD/MM/YYYY string values
    4. DDMMYYYY string values
    5. YYYY-MM-DD string values

    Returns:
        date object if valid, otherwise None.
    """

    # Case 1: Excel stores DOB as datetime
    if isinstance(value, datetime):
        return value.date()

    # Case 2: Value is already a date
    if isinstance(value, date):
        return value

    # Case 3: DOB is stored as text
    if isinstance(value, str):

        value = value.strip()

        supported_formats = [
            "%d/%m/%Y",
            "%d%m%Y",
            "%Y-%m-%d"
        ]

        for date_format in supported_formats:
            try:
                return datetime.strptime(
                    value,
                    date_format
                ).date()

            except ValueError:
                continue

    # Invalid or unsupported DOB
    return None


def matches(path, enrollment, dob):
    workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        for key, value in workbook.active.iter_rows(min_row=2, max_col=2, values_only=True):
            if key is not None and str(key).strip() == enrollment:
                return normalize_excel_dob(value) == dob
        return False
    finally:
        workbook.close()

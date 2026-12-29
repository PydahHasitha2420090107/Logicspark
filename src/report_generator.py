"""CSV report serialization helpers."""

from io import StringIO

import pandas as pd


def dataframe_csv(frame: pd.DataFrame) -> bytes:
    output = StringIO()
    frame.to_csv(output, index=False)
    return output.getvalue().encode("utf-8-sig")


def select_status(frame: pd.DataFrame, statuses: set[str]) -> pd.DataFrame:
    if frame.empty or "status" not in frame.columns:
        return frame.copy()
    return frame[frame["status"].isin(statuses)].copy()

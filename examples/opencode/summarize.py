"""Count HTTP outcomes in a local LLM Route Mock transcript. Prints no input values."""
import collections
import json
import sys


def summarize(lines):
    outcomes = collections.Counter()
    for line in lines:
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except ValueError:
            raise ValueError("Expected one JSON object per line.") from None
        if not isinstance(record, dict):
            raise ValueError("Expected an object.")
        if "base_url" in record:
            continue
        if record.get("path") != "/v1/chat/completions":
            outcomes["other"] += 1
        elif record.get("status") == 200 and record.get("result") == "chat":
            outcomes["chat"] += 1
        elif record.get("status") == 404 and record.get("result") == "model_mismatch":
            outcomes["model mismatch"] += 1
        else:
            outcomes["other"] += 1
    return outcomes


if __name__ == "__main__":
    try:
        counts = summarize(sys.stdin)
    except ValueError as error:
        sys.exit(str(error))
    for key in ("chat", "model mismatch", "other"):
        print(f"{key:16} {counts[key]}")
    if not counts.total():
        sys.exit("No results in the log.")

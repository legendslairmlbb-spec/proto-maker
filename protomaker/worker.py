"""Proses anak untuk pekerjaan CAD. Kemajuan ditulis sebagai baris JSON ke stdout, hasil ke berkas."""

from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path


def main() -> int:
    job_path, result_path = Path(sys.argv[1]), Path(sys.argv[2])

    def say(text: str) -> None:
        sys.stdout.write(json.dumps({"step": text}, ensure_ascii=False) + "\n")
        sys.stdout.flush()

    say("Menyiapkan mesin CAD")
    from .cad.engine import DesignError
    from .cad.sandbox import CodeError
    from .pipeline import run
    from .plan.planner import PlanError
    try:
        job = json.loads(job_path.read_text(encoding="utf-8"))
        result = {"result": run(job, say)}
    except (DesignError, PlanError, CodeError) as e:
        result = {"error": str(e), "rounds": getattr(e, "rounds", [])}
    except Exception as e:                                    # noqa: BLE001  proses ini harus selalu meninggalkan jawaban
        traceback.print_exc()
        result = {"error": f"Mesin CAD gagal: {type(e).__name__}: {e}", "rounds": [], "internal": True}
    tmp = result_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    tmp.replace(result_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

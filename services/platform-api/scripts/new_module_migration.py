"""Generate a migration for one or more NEW module schemas.

    uv run python scripts/new_module_migration.py <rev-id> <slug> <schema>[,<schema>...]

Runs Alembic autogenerate restricted to the given schemas, then adds the schema creation
(with USAGE granted to the runtime role) to upgrade() and the schema drop to downgrade().
For changes to an EXISTING schema use plain ``alembic revision --autogenerate``.
"""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    rev, slug, schemas_arg = sys.argv[1:4]
    schemas = schemas_arg.split(",")
    subprocess.run(  # developer tool: fixed arguments, alembic from the project venv
        [
            "alembic",
            "-x",
            f"schemas={schemas_arg}",
            "revision",
            "--autogenerate",
            "-m",
            slug,
            "--rev-id",
            rev,
        ],
        cwd=ROOT,
        check=True,
    )
    path = ROOT / "alembic" / "versions" / f"{rev}_{slug}.py"
    text = path.read_text(encoding="utf-8")
    text = text.replace(
        "from alembic import op\n",
        "from alembic import op\n\nfrom app.shared.db.migration_helpers import "
        "create_module_schema, drop_module_schema\n",
        1,
    )
    creates = "".join(f'    create_module_schema("{s}")\n' for s in schemas)
    drops = "".join(f'    drop_module_schema("{s}")\n' for s in schemas)
    text = re.sub(r"(def upgrade\(\) -> None:\n)", r"\1" + creates, text, count=1)
    text = re.sub(
        r"(def downgrade\(\) -> None:\n(?:.*\n)*?)(\Z)",
        lambda m: m.group(1).rstrip("\n") + "\n" + drops,
        text,
        count=1,
    )
    path.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()

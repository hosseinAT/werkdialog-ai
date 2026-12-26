import argparse
import json

from werkdialog.api import app


def main() -> None:
    parser = argparse.ArgumentParser(description="WerkDialog AI")
    parser.add_argument("action", choices=("serve", "openapi"))
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=8040, type=int)
    args = parser.parse_args()
    if args.action == "serve":
        import uvicorn

        uvicorn.run(app, host=args.host, port=args.port, access_log=False)
    else:
        print(json.dumps(app.openapi(), indent=2, sort_keys=True, ensure_ascii=False))


if __name__ == "__main__":
    main()

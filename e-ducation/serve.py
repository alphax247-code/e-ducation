"""Start the server with the best available engine. One process only: live-room state is kept in memory.
Settings come from .env (written by the installer) or from real environment variables."""
import os
import sys

from app import create_app

app = create_app()
host, port = os.getenv("HOST", "127.0.0.1"), int(os.getenv("PORT", "8080"))


def main():
    print(f"e-Ducation is running at http://{'localhost' if host in ('127.0.0.1', '0.0.0.0') else host}:{port}  (staff console: /staff)\nPress Ctrl+C to stop.", flush=True)
    if os.name != "nt":
        try:
            import gunicorn  # noqa: F401
        except ImportError:
            pass
        else:
            os.execv(sys.executable, [sys.executable, "-m", "gunicorn", "--workers", "1", "--threads", "64", "--timeout", "120",
                                      "--bind", f"{host}:{port}", "serve:app"])
    try:
        import waitress
    except ImportError:
        app.run(host=host, port=port, threaded=True)
    else:
        waitress.serve(app, host=host, port=port, threads=32)


if __name__ == "__main__":
    main()

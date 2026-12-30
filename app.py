from argparse import ArgumentParser

from mywinecellar import create_app

app = create_app()


def main():
    parser = ArgumentParser(description="Start MyWineCellar.")
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Use Flask's development server instead of Waitress.",
    )
    args = parser.parse_args()

    if args.debug:
        app.run(host="127.0.0.1", port=5000, debug=True)
        return

    from waitress import serve

    serve(app, host="127.0.0.1", port=3000)


if __name__ == "__main__":
    main()

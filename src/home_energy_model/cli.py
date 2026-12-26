import argparse


def main():
    parser = argparse.ArgumentParser(description="Domestic energy modelling")
    parser.add_argument("--version", action="version", version="0.1.0")
    parser.parse_args()
    parser.print_help()

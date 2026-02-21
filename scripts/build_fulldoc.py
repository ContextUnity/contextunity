#!/usr/bin/env python3
"""
Combines all *-fulldoc.md files from services into a single file at docs/contextunity-fulldoc.md.
"""

import glob
import os


def main():
    root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    services_dir = os.path.join(root_dir, "services")
    output_file = os.path.join(root_dir, "docs", "contextunity-fulldoc.md")

    # Find all fulldoc files
    pattern = os.path.join(services_dir, "*", "*-fulldoc.md")
    fulldoc_files = sorted(glob.glob(pattern))

    if not fulldoc_files:
        print("No *-fulldoc.md files found in services/*/")
        return

    print(f"Found {len(fulldoc_files)} fulldoc files. Assembling...")

    with open(output_file, "w", encoding="utf-8") as out_f:
        out_f.write("# ContextUnity Complete Documentation\n\n")
        out_f.write("> **Auto-generated file.** Do not edit directly.\n")
        out_f.write("> This document is a combination of all `*-fulldoc.md` files from individual services.\n\n")
        out_f.write("---\n\n")

        for file_path in fulldoc_files:
            service_name = os.path.basename(os.path.dirname(file_path))
            print(f"Processing: {service_name}")

            out_f.write(f"\n<!-- START: {service_name} -->\n")

            with open(file_path, "r", encoding="utf-8") as in_f:
                content = in_f.read()
                out_f.write(content)

            out_f.write(f"\n<!-- END: {service_name} -->\n\n---\n")

    print(f"\nSuccessfully generated {output_file}")


if __name__ == "__main__":
    main()

"""Write a plain-text receipt of an Xcode test result bundle.

    python3 -I evidence/ios/app-store-build-4/xcresult_receipt.py <result>.xcresult

Prints the device, OS, totals and every test case with its result, from
`xcrun xcresulttool get test-results summary|tests`. Exit 0 only when the bundle says the
run passed and it holds at least one passed test; 1 when it failed; 2 when it can not be read.
"""
import json
import subprocess
import sys


def tool(kind: str, path: str) -> dict:
    out = subprocess.run(["xcrun", "xcresulttool", "get", "test-results", kind, "--path", path, "--format", "json"],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    path = sys.argv[1]
    try:
        summary = tool("summary", path)
        tests = tool("tests", path)
    except (subprocess.CalledProcessError, json.JSONDecodeError, OSError) as e:
        print(f"CAN NOT READ {path}: {type(e).__name__}")
        return 2
    for d in summary.get("devicesAndConfigurations", []):
        dev = d["device"]
        print(f"device: {dev.get('deviceName')} ({dev.get('modelName')}), {dev.get('platform')} {dev.get('osVersion')} ({dev.get('osBuildNumber')})")
    print(f"result: {summary.get('result')}; passed {summary.get('passedTests')}, failed {summary.get('failedTests')}, "
          f"skipped {summary.get('skippedTests')}, expected failures {summary.get('expectedFailures')}")
    for f in summary.get("testFailures", []):
        print(f"failure: {f.get('testIdentifierString')}: {f.get('failureText')}")

    def walk(node: dict, path: list[str]) -> None:
        name = node.get("name", "")
        if node.get("nodeType") == "Test Case":
            print(f"  {node.get('result'):8} {' / '.join(path[1:] + [name])}")
            return
        for child in node.get("children", []):
            walk(child, path + [name])

    print("test cases:")
    for node in tests.get("testNodes", []):
        walk(node, [])
    passed = summary.get("result") == "Passed" and (summary.get("passedTests") or 0) > 0
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())

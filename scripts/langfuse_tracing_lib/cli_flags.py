"""Argparse flags shared by the setup and install commands."""


def add_capture_content_flag(parser):
    capture = parser.add_mutually_exclusive_group()
    capture.add_argument(
        "--capture-content",
        action="store_const",
        const=True,
        default=None,
        help="Also upload prompts, responses and tool input/output "
        "(default: names, timings and token counts only; when keys are kept, "
        "the stored choice is kept unless you pass this or --no-capture-content)",
    )
    capture.add_argument(
        "--no-capture-content",
        dest="capture_content",
        action="store_const",
        const=False,
        help="Upload names, timings and token counts only",
    )

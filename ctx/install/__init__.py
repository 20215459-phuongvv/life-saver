"""Installation helpers — shell hooks + AI tool configs."""
from .shell import detect_shell, ShellType, install_shell_hook, uninstall_shell_hook
from .tools import install_all_tools, uninstall_all_tools, ToolFilter

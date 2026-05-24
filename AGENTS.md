
## ctx — context optimizer
Pipe shell command output through `ctx compress` to reduce token usage:
```
<command> 2>&1 | ctx compress --cmd <name>
```

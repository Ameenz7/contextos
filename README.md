```text
 ▄███████▄     ██████╗ ██████╗ ███╗   ██╗████████╗███████╗██╗  ██╗████████╗ ██████╗ ███████╗
██▀     ▀▀    ██╔════╝██╔═══██╗████╗  ██║╚══██╔══╝██╔════╝╚██╗██╔╝╚══██╔══╝██╔═══██╗██╔════╝
██  ███████   ██║     ██║   ██║██╔██╗ ██║   ██║   █████╗   ╚███╔╝    ██║   ██║   ██║███████╗
██  ████      ██║     ██║   ██║██║╚██╗██║   ██║   ██╔══╝   ██╔██╗    ██║   ██║   ██║╚════██║
██▄  ░░  ▄▄   ╚██████╗╚██████╔╝██║ ╚████║   ██║   ███████╗██╔╝ ██╗   ██║   ╚██████╔╝███████║
 ▀███████▀     ╚═════╝ ╚═════╝ ╚═╝  ╚═══╝   ╚═╝   ╚══════╝╚═╝  ╚═╝   ╚═╝    ╚═════╝ ╚══════╝

              Load only the context each Claude Code session needs.
```

<p align="center">
  <a href="https://github.com/Ameenz7/contextos/actions/workflows/tests.yml"><img src="https://img.shields.io/github/actions/workflow/status/Ameenz7/contextos/tests.yml?branch=main&style=flat-square&label=tests&color=2DD4BF" alt="Tests"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-2DD4BF?style=flat-square" alt="MIT license"></a>
  <a href="https://www.python.org/downloads/"><img src="https://img.shields.io/badge/python-3.10%2B-2DD4BF?style=flat-square" alt="Python 3.10+"></a>
  <a href="https://github.com/Ameenz7/contextos/blob/main/pyproject.toml"><img src="https://img.shields.io/badge/dependencies-none-2DD4BF?style=flat-square" alt="No dependencies"></a>
  <a href="https://github.com/Ameenz7/contextos#set-it-up-in-claude-desktop"><img src="https://img.shields.io/badge/Claude%20Code-plugin-2DD4BF?style=flat-square" alt="Claude Code plugin"></a>
  <a href="https://pi.dev/packages/pi-contextos"><img src="https://img.shields.io/badge/pi-package-2DD4BF?style=flat-square" alt="pi package"></a>
</p>

---

**Using pi?** Run `pi install npm:pi-contextos`, then type `/contextos bench minimal` in pi to see what you'd save. See [Use it with pi](#use-it-with-pi). Everything else on this page is about Claude.

**Claude Desktop feels full before you even start?** Every plugin, skill and connector you add is loaded into every new session, whether you need it or not. ContextOS turns off what you don't use, and keeps what you do.

**62.8k → 18.9k tokens** before you type anything. That's **70% less**, in Claude Desktop:

| Before | After `/contextos:apply minimal` |
|:---:|:---:|
| <img src="assets/desktop-before.png" alt="Claude Desktop /context before: 62.8K of 400K tokens, including 20.6K of MCP tools and 9K of skills, plus 70.7K of deferred MCP tools" width="420"> | <img src="assets/desktop-after.png" alt="Claude Desktop /context after: 18.9K of 400K tokens, with no MCP tools and 400 tokens of skills" width="420"> |

<sub>Real `/context` screenshots from new Claude Desktop sessions on one Linux computer. Another 70.7k tokens of on-demand ("deferred") connector and app tools are gone too. Your numbers depend on what you have installed.</sub>

## Set it up in Claude Desktop

You need Python 3.10 or newer, and Claude Code installed on Linux, macOS or WSL.

**1. Install the plugin.** Run this in a terminal, or paste it into a session in Desktop's **Code** tab and ask Claude to run it:

```bash
claude plugin marketplace add Ameenz7/contextos
claude plugin install contextos@contextos
```

**2. Quit and reopen Claude Desktop.** ContextOS now shows up in your plugins:

<p align="center">
  <img src="assets/desktop-plugin.png" alt="The ContextOS plugin page in Claude Desktop" width="600">
</p>

**3. See where you start.** Open a new session in the Code tab and type `/context`. Note the number.

**4. Go lean.** In the same session, type one of these:

| Type this | What stays on |
|---|---|
| `/contextos:favorites` | Only what you pick from a list |
| `/contextos:apply minimal` | Only Claude's core tools and your project's instructions |

This covers the project folder you have open. To cover everything, or if you use Desktop without opening a project folder, go for **everywhere**: `/contextos:apply minimal --scope user`. Claude checks with you first.

**5. Open another new session** and type `/context` again. The session you were in doesn't change.

## What it changes on your computer

ContextOS works by editing **your Claude Code settings**, and only when you run `apply` or `reset`:

| | |
|---|---|
| **Changes** | `~/.claude/settings.json` for everywhere, or `.claude/settings.local.json` in one project. It turns plugins, skills and connectors off, and adds `permissions.deny` rules that block the tools you didn't keep. It never adds permissions. |
| **Reads** | Your Claude settings, your installed plugins and skills, and recent session logs in `~/.claude/projects`. Those logs contain your conversations, but ContextOS keeps only tool names and token counts from them. |
| **Saves** | Its own files in `~/.config/contextos` and in your project's `.contextos` folder, including what it needs to undo `apply`. |
| **Sends** | Nothing. It has no network code and no tracking. It does run Claude Code's own `/context` command to measure. |

To see the changes before making them, run `contextos apply minimal --dry-run`. The [reference](docs/reference.md#how-apply-works) lists every setting.

## Turn it off

```text
/contextos:reset                  one project
/contextos:reset --scope user     everywhere
```

Your settings go back to how they were. ContextOS itself is never turned off, so this always works.

## Good to know

- **What does `minimal` turn off?** Plugins, skills, connectors such as Gmail and Figma, Desktop's browser pane, publishing artifacts, and commands such as `/code-review`. Core tools like reading, editing and running commands always stay.
- **I miss something.** Type `/contextos:favorites` and add it. The list shows what each item costs.
- **"Everywhere" includes your terminal.** Desktop and the terminal share the same settings.
- **I added a new connector.** Use it in one session, then run `apply` again. New connectors aren't blocked until you do.
- **Do I need the GitHub or GitLab connector?** Often not. If `gh` or `glab` is installed and logged in, Claude can use it as a normal command.
- **Can it reach zero?** No. Claude's own prompt and core tools always load.
- **Is it private?** Yes, everything stays on your computer. See [what it changes](#what-it-changes-on-your-computer).

## Use it in the terminal

The plugin is enough for Desktop. For the `contextos` command in your own terminal:

```bash
pipx install git+https://github.com/Ameenz7/contextos
```

No pipx? Run `sudo apt install pipx` (Debian/Ubuntu) or `brew install pipx` (macOS), then `pipx ensurepath`.

| You want | Run |
|---|---|
| One lean session, no settings changed | `contextos launch minimal --execute` |
| Every new session in this folder lean | `contextos apply minimal` |
| Every new session everywhere lean | `contextos apply minimal --scope user` |
| To choose what to keep | `contextos favorites pick`, then `contextos apply favorites` |
| To see what's applied | `contextos status` |
| To measure the saving | `contextos bench minimal` |
| To undo | `contextos reset` |

## Use it with pi

ContextOS also works with the [pi coding agent](https://pi.dev). You need Python 3.10 or newer.

```bash
pi install npm:pi-contextos
```

Then, inside pi:

| Type this | What it does |
|---|---|
| `/contextos bench minimal` | Estimates what you'd save, without sending anything to a model |
| `/contextos apply minimal` | Turns off your packages, skills, extensions and MCP servers in new sessions. It asks first. |
| `/contextos favorites add package:NAME` | Adds something to keep. Then run `/contextos apply favorites`. |
| `/contextos reset` | Puts everything back |

`apply` changes `settings.json` and `mcp.json` in `~/.pi/agent`, for every folder. Pi starts much lighter than Claude Desktop, so expect a smaller saving unless you have many packages or MCP servers. See the [reference](docs/reference.md#pi) for details.

## Update

```bash
claude plugin marketplace update contextos
claude plugin update contextos@contextos
pipx reinstall contextos        # only if you installed the terminal command
pi update npm:pi-contextos      # only if you installed it in pi
```

Restart Claude Desktop afterwards.

## Learn more

- [Reference](docs/reference.md): all commands, custom profiles, and exactly which settings change
- [Changelog](CHANGELOG.md)
- [Report a problem](https://github.com/Ameenz7/contextos/issues)

## Development

```bash
git clone https://github.com/Ameenz7/contextos && cd contextos
PYTHONPATH=src python -m unittest discover -s tests -v
PYTHONPATH=src python -m contextos --help    # run the CLI from the checkout
claude --plugin-dir .                         # load the plugin for one session
```

## License

[MIT](LICENSE)

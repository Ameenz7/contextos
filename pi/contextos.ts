/**
 * Adds /contextos to pi by running the ContextOS CLI from this package.
 *
 * It registers only a command and shows results as notifications, so it adds
 * nothing to the model's context.
 */
import { fileURLToPath } from "node:url";
import type { ExtensionAPI, ExtensionCommandContext } from "@earendil-works/pi-coding-agent";

const CLI = fileURLToPath(new URL("../bin/contextos", import.meta.url));
const TARGETED_COMMANDS = new Set(["inventory", "measure", "bench", "apply", "reset"]);
const COMMANDS = new Set([...TARGETED_COMMANDS, "favorites", "profiles", "status"]);
const SUGGESTIONS = [
	"apply minimal",
	"apply favorites",
	"bench minimal",
	"favorites",
	"favorites add",
	"favorites remove",
	"inventory",
	"measure",
	"profiles",
	"reset",
	"status",
];
const USAGE = `Usage: /contextos <command>\n\n${SUGGESTIONS.map((suggestion) => `  ${suggestion}`).join("\n")}`;

type Level = "info" | "error";

function show(ctx: ExtensionCommandContext, text: string, level: Level = "info"): void {
	if (ctx.hasUI) ctx.ui.notify(text, level);
	else console.log(text);
}

export default function contextos(pi: ExtensionAPI): void {
	/** Run the CLI and return its output. Failures throw with the CLI's own message. */
	async function run(args: string[], ctx: ExtensionCommandContext): Promise<string> {
		ctx.ui.setStatus("contextos", `ContextOS: ${args[0]}...`);
		try {
			const result = await pi.exec("python3", [CLI, ...args], { cwd: ctx.cwd, signal: ctx.signal });
			const output = [result.stdout, result.stderr].map((text) => text.trim()).filter(Boolean).join("\n");
			if (result.code !== 0) {
				throw new Error(output || "could not run python3; ContextOS needs Python 3.10 or newer");
			}
			return output;
		} finally {
			ctx.ui.setStatus("contextos", undefined);
		}
	}

	/** Applying changes settings for every folder, so show what it does and ask first. */
	async function confirmApply(args: string[], ctx: ExtensionCommandContext): Promise<boolean> {
		if (!ctx.hasUI) throw new Error("apply asks for confirmation; run it in an interactive session");
		const preview = await run([...args, "--dry-run"], ctx);
		return ctx.ui.confirm("Apply this ContextOS profile to all new pi sessions?", preview);
	}

	pi.registerCommand("contextos", {
		description: "Choose what new pi sessions load",
		getArgumentCompletions: (prefix) => {
			const matches = SUGGESTIONS.filter((suggestion) => suggestion.startsWith(prefix));
			return matches.length > 0 ? matches.map((value) => ({ value, label: value })) : null;
		},
		handler: async (input, ctx) => {
			const args = input.split(/\s+/).filter(Boolean);
			const [command] = args;
			if (!command || !COMMANDS.has(command)) {
				show(ctx, USAGE, command ? "error" : "info");
				return;
			}
			if (TARGETED_COMMANDS.has(command)) args.push("--target", "pi");
			try {
				const needsConfirmation = command === "apply" && !args.includes("--dry-run");
				if (needsConfirmation && !(await confirmApply(args, ctx))) return;
				show(ctx, await run(args, ctx));
			} catch (error) {
				show(ctx, error instanceof Error ? error.message : String(error), "error");
			}
		},
	});
}

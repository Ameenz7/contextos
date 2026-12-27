// Records the first request pi would send, then stops pi before it is sent.
// Exiting is what keeps a benchmark free, so it must happen even if recording fails.
import { writeFileSync } from "node:fs";

function requestTools(payload) {
  // Anthropic and OpenAI, then Google, then Bedrock.
  return payload.tools ?? payload.config?.tools ?? payload.toolConfig?.tools ?? null;
}

export default function (pi) {
  pi.on("before_provider_request", (event, ctx) => {
    try {
      const record = {
        prompt: ctx.getSystemPrompt(),
        tools: requestTools(event.payload),
        activeTools: pi.getActiveTools().length,
        model: ctx.model?.id,
        contextWindow: ctx.model?.contextWindow,
      };
      writeFileSync(process.env.CONTEXTOS_PROBE_OUTPUT, JSON.stringify(record));
    } catch (error) {
      console.error(`ContextOS probe failed: ${error}`);
    } finally {
      process.exit(0);
    }
  });
}

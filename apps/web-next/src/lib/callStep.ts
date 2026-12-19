/** A call step keeps "what to do" and a sample line in one text, written by the agent builder as:
 * `Ask the budget. For example: 'What budget do you have in mind?'` (agent_builder/service.py,
 * `_step_text`). The Call flow tab shows them apart and joins them back the same way. */
const WITH_EXAMPLE = /^(?:([\s\S]*) )?For example: '([\s\S]+)'$/;

export function splitStep(instructions: string): { what: string; example: string } {
  const m = WITH_EXAMPLE.exec(instructions);
  return m ? { what: m[1] ?? "", example: m[2] ?? "" } : { what: instructions, example: "" };
}

export function joinStep(what: string, example: string): string {
  return example ? `${what ? `${what} ` : ""}For example: '${example}'` : what;
}

/** "once they agree to talk" -> "they agree to talk", to read after "Next when". */
export function condition(moveOnWhen: string): string {
  return moveOnWhen.trim().replace(/^(once|when|after)\s+/i, "");
}

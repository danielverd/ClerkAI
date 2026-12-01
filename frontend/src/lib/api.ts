const API_BASE = import.meta.env.VITE_API_URL ?? 'http://localhost:8000';

export interface Message {
	role: 'user' | 'assistant';
	content: string;
}

// A document earlier answers in this conversation drew on, plus the
// named graphs that contain or reference it. Round-tripped verbatim:
// received in done.debug.focus, sent back on the next request.
export interface FocusDoc {
	doc: string;
	label?: string;
	graphs: string[];
}

export type StreamEvent =
	| { type: 'token'; text: string }
	| { type: 'table'; csv: string }
	| { type: 'status'; text: string }
	| { type: 'done'; debug: Record<string, unknown> | null; output_mode: string };

export async function sendMessageStream(
	message: string,
	history: Message[],
	focus: FocusDoc[],
	onEvent: (event: StreamEvent) => void
): Promise<void> {
	const res = await fetch(`${API_BASE}/chat/stream`, {
		method: 'POST',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ message, history, focus }),
	});

	if (!res.ok || !res.body) {
		throw new Error(`API error: ${res.status}`);
	}

	const reader = res.body.getReader();
	const decoder = new TextDecoder();
	let buffer = '';

	const dispatch = (line: string) => {
		const trimmed = line.trim();
		if (!trimmed) return;
		try {
			onEvent(JSON.parse(trimmed) as StreamEvent);
		} catch (e) {
			console.error('Failed to parse stream line:', trimmed, e);
		}
	};

	while (true) {
		const { done, value } = await reader.read();
		if (done) break;
		buffer += decoder.decode(value, { stream: true });

		let nl = buffer.indexOf('\n');
		while (nl !== -1) {
			dispatch(buffer.slice(0, nl));
			buffer = buffer.slice(nl + 1);
			nl = buffer.indexOf('\n');
		}
	}

	// Flush any final partial line (no trailing newline)
	if (buffer) dispatch(buffer);
}

<script lang="ts">
	import { sendMessageStream, type FocusDoc, type Message } from '$lib/api';
	import { marked } from 'marked';
	import DOMPurify from 'dompurify';

	function renderMarkdown(text: string): string {
		const raw = marked.parse(text, { async: false }) as string;
		return DOMPurify.sanitize(raw);
	}

	let messages: (Message & { debug?: Record<string, unknown> | null; output_mode?: string })[] =
		$state([]);
	let input = $state('');
	let loading = $state(false);
	let statusText = $state('');
	// Documents earlier answers drew on, round-tripped so follow-up
	// queries can scope without re-searching.
	let focus: FocusDoc[] = $state([]);
	let showDebug = $state(false);
	let chatContainer: HTMLElement | undefined = $state();
	let textareaEl: HTMLTextAreaElement | undefined = $state();

	function scrollToBottom() {
		if (chatContainer) {
			setTimeout(() => {
				chatContainer!.scrollTop = chatContainer!.scrollHeight;
			}, 0);
		}
	}

	function autoResize() {
		if (!textareaEl) return;
		textareaEl.style.height = 'auto';
		textareaEl.style.height = Math.min(textareaEl.scrollHeight, 240) + 'px';
	}

	async function handleSubmit() {
		const text = input.trim();
		if (!text || loading) return;

		input = '';
		autoResize();
		messages.push({ role: 'user', content: text });
		loading = true;
		scrollToBottom();

		const history: Message[] = messages
			.slice(0, -1)
			.map((m) => ({ role: m.role, content: m.content }));

		const assistantIdx = messages.length;
		messages.push({ role: 'assistant', content: '' });

		try {
			await sendMessageStream(text, history, focus, (evt) => {
				const msg = messages[assistantIdx];
				if (evt.type === 'token') {
					msg.content += evt.text;
					scrollToBottom();
				} else if (evt.type === 'table') {
					msg.content = evt.csv;
					msg.output_mode = 'table';
					scrollToBottom();
				} else if (evt.type === 'status') {
					statusText = evt.text;
				} else if (evt.type === 'done') {
					msg.debug = evt.debug;
					msg.output_mode = evt.output_mode ?? msg.output_mode;
					focus = (evt.debug?.focus as FocusDoc[]) ?? focus;
				}
			});
		} catch (e) {
			messages[assistantIdx].content =
				`Error: ${e instanceof Error ? e.message : 'Unknown error'}`;
		} finally {
			loading = false;
			statusText = '';
			scrollToBottom();
		}
	}

	function handleKeydown(e: KeyboardEvent) {
		if (e.key === 'Enter' && !e.shiftKey) {
			e.preventDefault();
			handleSubmit();
		}
	}

	function parseCSV(csv: string): string[][] {
		return csv
			.trim()
			.split('\n')
			.map((line) => {
				const cells: string[] = [];
				let current = '';
				let inQuotes = false;

				for (let i = 0; i < line.length; i++) {
					const ch = line[i];
					if (inQuotes) {
						if (ch === '"' && line[i + 1] === '"') {
							current += '"';
							i++;
						} else if (ch === '"') {
							inQuotes = false;
						} else {
							current += ch;
						}
					} else if (ch === '"') {
						inQuotes = true;
					} else if (ch === ',') {
						cells.push(current.trim());
						current = '';
					} else {
						current += ch;
					}
				}
				cells.push(current.trim());
				return cells;
			});
	}

	const suggestions = [
		'What ordinances were passed in 2024?',
		'List the exhibits in the Margarita’s Garden contract',
		'Who is the city manager?',
		'Summarize the most recent resolution'
	];
</script>

<div class="flex h-screen flex-col bg-white text-brand-ink">
	<!-- Header -->
	<header class="border-b border-neutral-200/80 bg-white">
		<div class="mx-auto flex max-w-3xl items-center justify-between px-6 py-3">
			<div class="flex items-center gap-3">
				<div
					class="flex h-8 w-8 items-center justify-center rounded-md bg-brand-teal text-sm font-semibold tracking-tight text-white"
				>
					CG
				</div>
				<div>
					<h1 class="text-[15px] font-semibold leading-tight text-brand-ink">
						Coral Gables Clerk
					</h1>
					<p class="text-[12px] leading-tight text-neutral-500">
						City government document assistant
					</p>
				</div>
			</div>
			<label class="flex cursor-pointer items-center gap-2 text-[12px] text-neutral-500 hover:text-brand-ink">
				<input
					type="checkbox"
					bind:checked={showDebug}
					class="h-3.5 w-3.5 rounded border-neutral-300 text-brand-teal accent-brand-teal"
				/>
				Debug
			</label>
		</div>
	</header>

	<!-- Messages -->
	<div class="flex-1 overflow-y-auto" bind:this={chatContainer}>
		<div class="mx-auto max-w-3xl px-6 py-8">
			{#if messages.length === 0}
				<div class="flex min-h-[60vh] flex-col items-center justify-center text-center">
					<div
						class="mb-5 flex h-12 w-12 items-center justify-center rounded-xl bg-brand-teal-50 text-brand-teal"
					>
						<svg viewBox="0 0 24 24" fill="none" class="h-6 w-6" stroke="currentColor" stroke-width="1.8">
							<path d="M4 6h16M4 12h10M4 18h16" stroke-linecap="round" />
						</svg>
					</div>
					<h2 class="text-xl font-semibold text-brand-ink">How can I help?</h2>
					<p class="mt-1 text-sm text-neutral-500">
						Ask about ordinances, resolutions, contracts, officials, or meetings.
					</p>
					<div class="mt-8 grid w-full max-w-xl grid-cols-1 gap-2 sm:grid-cols-2">
						{#each suggestions as s}
							<button
								onclick={() => {
									input = s;
									handleSubmit();
								}}
								class="rounded-lg border border-neutral-200 bg-white px-4 py-3 text-left text-sm text-neutral-700 transition hover:border-brand-teal hover:bg-brand-teal-50 hover:text-brand-ink"
							>
								{s}
							</button>
						{/each}
					</div>
				</div>
			{/if}

			<div class="space-y-6">
				{#each messages as msg, i}
					{@const isEmptyAssistant =
						msg.role === 'assistant' && !msg.content && msg.output_mode !== 'table'}
					{#if !isEmptyAssistant}
						{#if msg.role === 'user'}
							<div class="flex justify-end">
								<div
									class="max-w-[80%] whitespace-pre-wrap rounded-2xl bg-brand-teal-50 px-4 py-2.5 text-[15px] leading-relaxed text-brand-ink"
								>
									{msg.content}
								</div>
							</div>
						{:else}
							<div class="flex gap-3">
								<div
									class="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-brand-teal text-[11px] font-semibold text-white"
								>
									CG
								</div>
								<div class="min-w-0 flex-1">
									{#if msg.output_mode === 'table'}
										{@const rows = parseCSV(msg.content)}
										<div class="overflow-x-auto rounded-lg border border-neutral-200">
											<table class="w-full text-sm">
												{#if rows.length > 0}
													<thead class="bg-brand-teal-50">
														<tr>
															{#each rows[0] as header}
																<th
																	class="border-b border-neutral-200 px-3 py-2 text-left font-semibold text-brand-ink"
																>
																	{header}
																</th>
															{/each}
														</tr>
													</thead>
													<tbody>
														{#each rows.slice(1) as row}
															<tr class="even:bg-neutral-50">
																{#each row as cell}
																	<td class="border-b border-neutral-100 px-3 py-2 text-neutral-700"
																		>{cell}</td
																	>
																{/each}
															</tr>
														{/each}
													</tbody>
												{/if}
											</table>
										</div>
									{:else}
										<div class="prose prose-sm max-w-none text-[15px] leading-relaxed">
											{@html renderMarkdown(msg.content)}
										</div>
									{/if}
								</div>
							</div>
						{/if}

						{#if showDebug && msg.debug}
							<div class="ml-10">
								<details class="rounded-lg border border-neutral-200 bg-neutral-50 text-xs">
									<summary
										class="cursor-pointer px-3 py-1.5 font-medium text-neutral-500 hover:text-brand-orange"
										>Debug info</summary
									>
									<pre class="overflow-x-auto p-3 text-neutral-700">{JSON.stringify(
											msg.debug,
											null,
											2
										)}</pre>
								</details>
							</div>
						{/if}
					{/if}
				{/each}

				{#if loading && messages[messages.length - 1]?.role === 'assistant' && !messages[messages.length - 1]?.content && messages[messages.length - 1]?.output_mode !== 'table'}
					<div class="flex gap-3">
						<div
							class="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-brand-teal text-[11px] font-semibold text-white"
						>
							CG
						</div>
						<div class="flex items-center gap-1.5 pt-2">
							<span class="h-1.5 w-1.5 animate-bounce rounded-full bg-brand-orange" style="animation-delay: 0ms"></span>
							<span class="h-1.5 w-1.5 animate-bounce rounded-full bg-brand-orange" style="animation-delay: 150ms"></span>
							<span class="h-1.5 w-1.5 animate-bounce rounded-full bg-brand-orange" style="animation-delay: 300ms"></span>
							<span class="ml-2 text-sm text-neutral-500">{statusText}</span>
						</div>
					</div>
				{/if}
			</div>
		</div>
	</div>

	<!-- Input -->
	<div class="bg-white">
		<div class="mx-auto max-w-3xl px-6 pb-6">
			<div
				class="flex items-end gap-2 rounded-2xl border border-neutral-200 bg-white px-3 py-2 shadow-sm transition focus-within:border-brand-teal focus-within:ring-2 focus-within:ring-brand-teal/15"
			>
				<textarea
					bind:value={input}
					bind:this={textareaEl}
					oninput={autoResize}
					onkeydown={handleKeydown}
					placeholder="Message Coral Gables Clerk…"
					rows="1"
					disabled={loading}
					class="max-h-60 min-h-[28px] flex-1 resize-none border-0 bg-transparent px-2 py-1.5 text-[15px] leading-relaxed text-brand-ink placeholder-neutral-400 focus:outline-none disabled:opacity-50"
				></textarea>
				<button
					onclick={handleSubmit}
					disabled={loading || !input.trim()}
					aria-label="Send"
					class="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-brand-teal text-white transition hover:bg-brand-orange disabled:cursor-not-allowed disabled:bg-neutral-200 disabled:text-neutral-400"
				>
					<svg viewBox="0 0 24 24" fill="none" class="h-4 w-4" stroke="currentColor" stroke-width="2.2">
						<path d="M5 12h14M13 6l6 6-6 6" stroke-linecap="round" stroke-linejoin="round" />
					</svg>
				</button>
			</div>
			<p class="mt-2 text-center text-[11px] text-neutral-400">
				Clerk can make mistakes. Verify important details with the official source.
			</p>
		</div>
	</div>
</div>

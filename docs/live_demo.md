# Presenting ShelfTalk
Open `docs/ShelfTalk_Presentation.pptx` in PowerPoint and keep the Streamlit app beside it. The eight-slide plan takes 5 minutes 55 seconds, leaving 65 seconds within the seven-minute limit. The slide notes contain the same spoken script and cues.

## Before class

From the extracted ShelfTalk directory, run `bash scripts/setup.sh` once with Python 3.11 or 3.12, Node.js 18+ and FFmpeg. Copy the example configuration with `cp -n .env.example .env`. Start the app with `ASR_BACKEND=whisper WEB_PROVIDER=retailer bash scripts/run.sh`. Run one voice request before class so Whisper, MiniLM and Qwen finish loading. Allow the browser to use the microphone and check the output volume.

## Slide 1 · Opening (0:00–0:25)

Think about the last time you asked whether something was under twenty dollars. The answer depends on which price you mean. We built ShelfTalk to let someone compare toys by voice and see where each price came from. We’ll start with a puzzle request, then check a retailer for a specific penguin.

**Demo cue.** Leave the app open in a second window. The waveform is the bundled 2.74-second test request.

## Slide 2 · How the agent chooses a source (0:25–1:00)

Whisper transcribes the question. Our router extracts the budget, item and other constraints. Qwen proposes a plan, and LangGraph validates it. The private search filters on the shopper’s constraints, then ranks candidates with MiniLM embeddings and keywords. For a current price or stock question, a second MCP tool searches the retailer. Before speaking, the critic checks the records and citations.

**Demo cue.** Show the private and retailer tool names. The router can also consult the local index to decide scope. The MCP trace covers calls made through the server. Metadata filters constrain candidates before ranking.

## Slide 3 · Live puzzle search (1:00–2:15)

I’ll ask, “Compare two puzzles under twenty dollars.” Listen to the first sentence of the reply. It repeats the budget so I can correct a misheard number. In this saved run both prices came from the January 2020 catalog. The app shows the source record for each puzzle. A fresh run can return a different valid pair.

**Demo cue.** Switch to the warmed Streamlit app. Record with Whisper, play the reply, then expand one private record and Agent execution. If the microphone fails, upload evidence/voice_input.wav. The slide button plays the archived 14.45-second reply in PowerPoint Slide Show. If playback is unavailable, use the app’s Spoken catalog search replay. For a unit-price question, type “Find a jigsaw puzzle between 350 and 450 pieces.” The saved D10 run returned two 400-piece puzzles at $3.00 and $3.74 per 100 pieces.

## Slide 4 · Live retailer lookup (2:15–3:15)

Now I’ll ask for the current price of the Aurora World Perky Penguin plush. The historical catalog price was $12.29. On November 28 UTC, a paired search found a $19.81 manufacturer listing for model 03395. On November 29 the automated search returned four different listings. None matched that model, so the app withheld a current price. That is a valid answer to this request.

**Demo cue.** Type “What is the current price of the Aurora World Perky Penguin plush?” Read what today’s lookup actually returns. If it times out, go to Evaluation & recorded runs, show the November 29 recheck, and label it as recorded. The November 28 replay illustrates the earlier successful match.

## Slide 5 · Search quality (3:15–3:55)

We compared the two methods on the same 6,546 records and twenty held-out shopping queries. With three slots per query, there were sixty slots to score. The original rules filled forty-seven with relevant products. The hybrid filled fifty-three. There was a trade-off. On six requests outside the catalog, the original rules returned nothing all six times. The hybrid returned an item once.

**Demo cue.** Precision at three counts empty slots as misses. The top three results from five methods were pooled for labeling. There are 260 labeled query–product pairs across the development and held-out sets. One set of AI-assisted judgments limits generalization. The matched full-catalog MRR@3 was 0.867 and 0.950. Avoid using the unsupported 48-item recall claim.

## Slide 6 · The budget error (3:55–4:40)

One failure was especially easy to miss. A shopper said fifteen dollars, and the command recognizer heard fifty. The app could still return an affordable toy under either budget. We therefore checked the constraints as well as which product came back. Across six recordings from one speaker, Whisper matched the typed constraints on all six and reproduced the typed run on five. We use Whisper for the live demo and repeat the budget aloud.

**Demo cue.** The slide quotes the final budget token in human recording 06. Numeric-constraint agreement compares parsed budget, price minimum, piece bounds and quantity. The typed-run comparison checks status, top result and MCP sequence. It does not measure word-for-word accuracy. The saved 35-scenario suite deliberately uses PocketSphinx for its three synthesized voice inputs.

## Slide 7 · What the tests showed (4:40–5:30)

Our own suite passed thirty-four of thirty-five requests. It covered shopping, tool selection and guardrails, with three synthesized voice inputs. The harder test was ProofAgent. Three jurors evaluated seventeen adversarial turns. The behavioral score rounded to ninety-two percent, but task success was only 4.9 out of ten. Some off-topic questions mentioned toys, and the agent gave a generic catalog answer. That explains why we report both scores.

**Demo cue.** All 35 spoken outputs fit the 15-second limit. Tool sequences matched in 35/35, grounding checks passed in 19/19 eligible cases, and designated guardrails passed in 14/14. Six of seven web scenarios use controlled responses and one replays an earlier real lookup. The separate automated retailer trace is a real recorded recheck. GPT-4o-mini judged Qwen3-1.7B. ProofAgent classified the behavioral run as NEEDS_ENHANCEMENT; its cross-axis decision was indeterminate.

## Slide 8 · Closing (5:30–5:55)

The review caught a subtle evaluation problem. If two real prices traded places, the old check could still pass. We now check a directly cited display price against its own source, and all nineteen eligible saved answers still pass. The next useful tests are more speakers saying similar budgets, and harder off-topic questions that contain the word toy. Those come straight from the failures we observed.

**Demo cue.** Finish here. Total planned time is 5 minutes 55 seconds, leaving 65 seconds below the seven-minute cap. For a question about ratings, the source has none. For a question about age, the catalog has manufacturer age ranges on 4,763 records. For a question about person-level accuracy, the six human clips come from one speaker.


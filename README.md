# Dead Air

A voice agent can go quiet while every service looks healthy. This project runs 13 scripted calls through the [ElevenLabs Python SDK](https://github.com/elevenlabs/elevenlabs-python) (2.86.0) and records what the agent server, the app and the caller each get. Ten go wrong. A small guard, built on the SDK's public API, fixes six of them.

**[See the recorded calls](https://montassarbenmesmia.github.io/dead-air/)**

![A call where a tool returns a date and a Decimal. The SDK sends no answer; with the guard the agent gets the values.](docs/screenshot.png)

I built it from ElevenLabs' public code and documentation. It is not affiliated with ElevenLabs. The server is a local stand-in, so no API key, real voice or customer data is involved.

## What happens

Each case ran with `Conversation` and `AsyncConversation`, and both gave the same outcome.

| Call | SDK alone | With the guard | Already covered in |
|---|---|---|---|
| A tool returns a `Decimal` or a `datetime` | The agent never gets an answer. Nothing is logged. | Gets the values | |
| A tool returns `0` | The agent is told "called successfully" | Gets `0` | [#883](https://github.com/elevenlabs/elevenlabs-python/pull/883) |
| A tool finds nothing and returns `[]` | The agent is told "called successfully" | Gets `[]` | [#883](https://github.com/elevenlabs/elevenlabs-python/pull/883) |
| A tool fails with a private message | The message goes to the agent, which may read it out | "The tool failed." The detail is logged. | [Client tools docs](https://elevenlabs.io/docs/eleven-agents/customization/tools/client-tools) |
| A tool never finishes | The SDK never answers | The agent is told after a time limit | |
| The app's transcript handler raises | The call ends | The call continues and the error is logged | |
| A tool has a parameter named `tool_call_id` | The answer carries the wrong id | Not fixed | |
| A ping has no `ping_ms`, which the [protocol](https://elevenlabs.io/docs/eleven-agents/api-reference/eleven-agents/websocket) allows | The call ends if the app measures latency | Not fixed | [#895](https://github.com/elevenlabs/elevenlabs-python/pull/895) |
| A reply shares its id with the interruption before it | The caller hears nothing | Not fixed | [#829](https://github.com/elevenlabs/elevenlabs-python/issues/829) |
| A frame is valid JSON but not an object | The call ends | Not fixed | |

An empty last column means I found no report in the SDK's issue tracker on 26 December 2026. The three other calls are controls, which work with and without the guard. They include one where old audio must stay silent after an interruption.

## The freeze

My first full run never finished. After an `AsyncConversation` with one tool call, the process sometimes hung on Windows while closing its event loop.

The SDK sends the tool's result from the tools' own thread, on a socket that belongs to another loop. [Pull request #967](https://github.com/elevenlabs/elevenlabs-python/pull/967), by another contributor, had already described that cause and proposed a fix. I measured the effect, with one process per trial:

| Windows 11, Python 3.12 | Finished | Still running after 20 s |
|---|---|---|
| SDK alone | 166 | **34 of 200** |
| SDK, `ClientTools` given the conversation's loop | 200 | 0 of 200 |
| Guard, on the same loop | 200 | 0 of 200 |

The rate depends on timing and machine load, so expect a different number. An earlier run of the first row gave 37. Passing `ClientTools(loop=asyncio.get_running_loop())` was enough to avoid it here; the guard is not needed for that part.

## Run it

Python 3.11 or newer.

```sh
python -m venv .venv
. .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -e . --group dev
python -m dead_air.run          # the table, in about 40 seconds
python -m dead_air.freeze 40    # the freeze, one process per trial
pytest
```

## Use the guard

```python
from dead_air import GuardedClientTools, ToolError, keep_call_alive

tools = GuardedClientTools(asyncio.get_running_loop(), timeout=20)
tools.register("invoice", get_invoice)

conversation = AsyncConversation(
    client,
    agent_id,
    requires_auth=True,
    client_tools=tools,
    callback_user_transcript=keep_call_alive(save_transcript),
)
```

For the synchronous `Conversation`, leave the loop out. Raise `ToolError("That card was declined.")` when the agent may read the message to the caller.

## Decisions

- **Unknown types are refused.** Dates, `Decimal` and `UUID` become text. Anything else is an error, because `str(object)` can carry a password or an internal address to the agent.
- **A timeout is not a failure.** The tool may still finish, so the message tells the agent to check before repeating it. That matters for a payment.
- **No patched SDK.** The guard overrides one public method, `ClientTools.handle`. It cannot reach the last four cases, and the table says so.
- **Failures are tests.** The suite expects the ten failures. If a new SDK release fixes one, the test breaks and the table needs updating.

## Limits

- I have not run this against the real service. The stand-in follows the public protocol, and the shared-id case copies the sequence reported in #829. How often each case happens in production is unknown.
- What the real agent does when no answer comes depends on its own settings, such as `response_timeout_secs` on the tool.
- Python cannot stop a running thread. A synchronous tool that passes its limit keeps its thread, and enough of them would fill the pool.
- The guard does not check that a caller is allowed to use a tool, or validate its parameters. ElevenLabs' docs explain why your code must.
- Audio in the harness is text, so sound quality and real latency are outside this project.

## AI assistance

I built this with Claude Code. Every scenario states what should happen, and CI runs them all on Linux and Windows.

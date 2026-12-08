# 模型适配：统一聊天和工具调用，供应商专用参数不共用。
from openai import OpenAI


class BaseLLM:
    def __init__(self, api_key, model, reasoning_effort=None, system_prompt="", *, base_url=None):
        self.model = model
        self.reasoning_effort = reasoning_effort
        self.system_prompt = system_prompt
        self.client = OpenAI(api_key=api_key, base_url=base_url)

    def request_options(self):
        return {"reasoning_effort": self.reasoning_effort} if self.reasoning_effort else {}

    def messages(self, history):
        if self.system_prompt and (not history or history[0].get("role") != "system"):
            return [{"role": "system", "content": self.system_prompt}, *history]
        return list(history)

    def chat(self, hist, tools=None):
        options = self.request_options()
        if tools:
            options.update(tools=tools, tool_choice="auto")
        response = self.client.chat.completions.create(
            model=self.model, messages=self.messages(hist), stream=False, **options,
        )
        return response.choices[0].message


class DeepSeekLLM(BaseLLM):
    def __init__(self, api_key, model, reasoning_effort="high", system_prompt="", *, base_url=None):
        super().__init__(api_key, model, reasoning_effort, system_prompt,
                         base_url=base_url or "https://api.deepseek.com")

    def request_options(self):
        return {**super().request_options(), "extra_body": {"thinking": {"type": "enabled"}}}


class OpenAILLM(BaseLLM):
    def messages(self, history):
        # Durable history may contain prior DeepSeek assistant tool-call turns.
        return [{key: value for key, value in msg.items() if key != "reasoning_content"}
                for msg in super().messages(history)]


def make_llm(provider, api_key, options):
    if provider == "deepseek":
        cls, model, reasoning = DeepSeekLLM, "deepseek-reasoner", "high"
    elif provider == "openai":
        cls, model, reasoning = OpenAILLM, "gpt-4.1", None
    else:
        raise ValueError("agent.provider 必须是 deepseek 或 openai")
    return cls(api_key, options.get("model", model), options.get("reasoning_effort", reasoning),
               base_url=options.get("base_url"))

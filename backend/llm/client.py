"""兼容网关的结构化调用。由规划器、SQL 与知识归纳复用，统计每轮调用预算。"""

import json

from langchain_core.utils.function_calling import convert_to_openai_tool
from langchain_openai import ChatOpenAI


class Client:
    """配置共享模型。没有密钥时只运行离线规划。"""

    def __init__(self, cfg):
        """模型调用禁用隐式重试，异常由业务层处理。"""
        self.format = cfg.model_format
        self.llm = None
        if cfg.mode == "qwen":
            self.llm = ChatOpenAI(
                model=cfg.model,
                base_url=cfg.gateway,
                api_key=cfg.key,
                temperature=0,
                timeout=35,
                max_retries=0,
                max_tokens=1400,
            )

    async def ask(self, prompt, data, schema, name, metrics):
        """工具名和参数均校验。只发送本次任务所需的数据。"""
        if metrics["calls"] >= 7 or metrics["tokens"] >= 24000:
            raise ValueError("模型预算不足")
        metrics["calls"] += 1
        tool = convert_to_openai_tool(schema)
        tool["function"]["name"] = name
        llm = self.llm
        if self.format == "tool":
            llm = llm.bind_tools([tool], tool_choice=name)
        else:
            prompt += "仅输出 JSON。" + json.dumps(schema.model_json_schema(), ensure_ascii=False)
        messages = [("system", prompt), ("human", json.dumps(data, ensure_ascii=False, default=str))]
        result = await llm.ainvoke(messages)
        metrics["tokens"] += (result.usage_metadata or {}).get("total_tokens", 0)
        if self.format == "json":
            return schema.model_validate_json(result.content)
        (call,) = result.tool_calls
        if call["name"] != name:
            raise ValueError("非预期工具")
        return schema.model_validate(call["args"])

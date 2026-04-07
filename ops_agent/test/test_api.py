#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @Time    : 2026/4/7 17:35
# @Author  : pym
# @File    : test_api.py
# @Project : zm-agent-session-test
# @Desc    : 此处填写文件描述

import requests
import json

response = requests.post(
  url="https://aihubmix.com/v1/chat/completions",
  headers={
    "Authorization": "Bearer sk-v9PrlxxsZaQMF21L1694Be822bB746DbBd28736fEf87960b",
    "Content-Type": "application/json",
  },
  data=json.dumps({
    "model": "coding-glm-5.1-free",
    "messages": [
      {
        "role": "user",
        "content": "作为一名营销专家，请为我的产品创作一个吸引人的口号"
      },
      {
        "role": "assistant",
        "content": "当然，要创作一个吸引人的口号，请告诉我一些关于您产品的信息"
      },
      {
        "role": "user",
        "content": "智谱AI 开放平台"
      }
    ],
    "thinking": {"type": "enabled"}, # 支持参数disabled关闭思维链
    "max_tokens": 65536,
    "temperature": 1.0
  })
)

result = response.json()
print(result['choices'][0]['message']['content'])
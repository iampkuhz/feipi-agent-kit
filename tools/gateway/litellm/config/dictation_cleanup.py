"""在 LiteLLM 返回本地听写结果前，整理有明确线索的口语重复。"""

import re

from litellm.integrations.custom_logger import CustomLogger
from litellm.types.utils import TranscriptionResponse


HEADER = "x-feipi-dictation-cleanup"
PROTECTED = re.compile(
    r'(`[^`\n]*`|“[^”\n]*”|「[^」\n]*」|『[^』\n]*』|"[^"\n]*"|https?://[^\s，。！？；、]+)'
)
SENTENCE_BOUNDARY = re.compile(r"([。！？!?；;\n]+|\.(?=\s|$))")
CLAUSE_BOUNDARY = re.compile(r"([，,、：:](?![ \t]*\d)[ \t]*)")
FILLER = re.compile(r"\s*(?:嗯+|呃+|呃嗯|额+|呃那个|uh+|um+|erm+|就是说)\s*", re.I)
OPENING_FILLER = re.compile(
    r"^([ \t]*)(?:(?:[嗯呃]|就是说)[ \t]*)+"
    r"(?=我|你|他|她|这个|那个|今天|明天|接下来)"
)
CHINESE_RESTART = re.compile(
    r"(我们|你们|他们|她们|我想|我觉得|我希望|我说|这个|那个|就是|然后|所以|如果|应该)"
    r"(?:[ \t]*\1)+"
)
ENGLISH_RESTART = re.compile(
    r"\b(I|we|you|they|the|a|an|to|and|or|but)(?:[ \t]+\1)+\b", re.I
)
LEADING_RESTART = re.compile(
    r"(?:我们|你们|他们|她们|这个|那个|就是|然后|所以|如果|应该|"
    r"\b(?:I|we|you|they|the|a|an|to|and|or|but))$", re.I
)
UNFINISHED = re.compile(r"(?:的|把|用|将|与|跟|和|及|\b(?:the|a|an|to|of|for|and))$", re.I)
EMPHASIS = re.compile(
    r"非常|一定|千万|务必|绝对|必须|再次|(?:[一两二三四五六七八九十]|\d)[次遍]|"
    r"\b(?:very|really|absolutely|must|again|once|twice|times?)\b", re.I
)
HAN = re.compile(r"[\u3400-\u9fff]")
ACTION_RESTART = re.compile(r"(验证|测试|检查|确认|了解)一下([\u3400-\u9fff]{2,16})")
ACTION_ENDINGS = ("效果", "结果", "进度", "情况")
KEEP_ACTION = re.compile(r"不|别|未|无须|无需|禁止|分别|先|后|再|另|仍|只|也")


def starts_again(clause, previous):
    if not clause.casefold().startswith(previous.casefold()) or len(clause) <= len(previous):
        return False
    continuation = clause[len(previous)]
    return not previous[-1].isascii() or not continuation.isalnum()


def clean_sentence(text):
    parts = CLAUSE_BOUNDARY.split(text)
    if not any(part.strip() and not FILLER.fullmatch(part) for part in parts[::2]):
        return text

    clauses = []
    for index in range(0, len(parts), 2):
        clause = parts[index]
        separator = parts[index - 1] if index else ""
        if FILLER.fullmatch(clause):
            continue
        clause = CHINESE_RESTART.sub(r"\1", clause)
        clause = ENGLISH_RESTART.sub(r"\1", clause)
        current = clause.strip()
        if clauses and current:
            previous_separator, previous_clause = clauses[-1]
            previous = previous_clause.strip()
            restart = LEADING_RESTART.search(previous)
            if (
                restart
                and (restart.start() == 0 or restart[0].lower() in {"the", "a", "an"})
                and starts_again(current, restart[0])
            ):
                clauses[-1] = (previous_separator, previous_clause.rstrip() + current[len(restart[0]):])
                continue
            if UNFINISHED.search(previous) and starts_again(current, previous):
                clauses[-1] = (previous_separator, clause)
                continue
            if current == previous and not EMPHASIS.search(current):
                if len(HAN.findall(current)) >= 5 or len(current.split()) >= 4:
                    continue
            action = ACTION_RESTART.fullmatch(current)
            # “明天验证语音转写，验证一下语音转写效果”可合为一句。
            if action and not KEEP_ACTION.search(previous):
                verb, obj = action.groups()
                ending = next((
                    suffix for suffix in ACTION_ENDINGS
                    if obj.endswith(suffix) and previous.endswith(verb + obj[:-len(suffix)])
                ), None)
                if ending:
                    clauses[-1] = (previous_separator, previous_clause.rstrip() + ending)
                    continue
        clauses.append((separator if clauses else "", clause))
    return "".join(separator + clause for separator, clause in clauses)


def clean_dictation(text):
    sections = PROTECTED.split(text)
    for index in range(0, len(sections), 2):
        parts = SENTENCE_BOUNDARY.split(sections[index])
        sections[index] = "".join(
            part if offset % 2 else clean_sentence(part) for offset, part in enumerate(parts)
        )
    return OPENING_FILLER.sub(r"\1", "".join(sections))


class DictationCleanup(CustomLogger):
    async def async_post_call_response_headers_hook(
        self, data, user_api_key_dict, response, request_headers
    ):
        # LiteLLM 的转写路由在序列化前调用此钩子，并返回同一个 response 对象。
        if (
            request_headers.get(HEADER) == "on"
            and data.get("model") == "local_asr"
            and isinstance(response, TranscriptionResponse)
            and response.text
        ):
            cleaned = clean_dictation(response.text)
            if cleaned != response.text:
                response.text = cleaned
                return {HEADER: "applied"}
            return {HEADER: "unchanged"}
        return None


callback = DictationCleanup()

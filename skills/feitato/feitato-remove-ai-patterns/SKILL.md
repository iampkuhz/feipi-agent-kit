---
name: feitato-remove-ai-patterns
description: 校订任何文稿，包括当前任务中撰写或由其他 Skill 交来的稿件，删去 AI 套式、空泛修饰和无效格式，保留原意并贴合目标语气。用 $feitato-remove-ai-patterns 显式启用。
disable-model-invocation: true
install-scope: project
icon: pen-nib
color: magenta
---

# Unslop

按下列规则扫描并改写文稿，包含当前任务的产出和其他 Skill 交来的内容。保留原意和目标语气。规则编号供其他 Skill 引用，删项留下空号。

3. 删掉未提供事实的句尾 `-ing` 短语。
5. 写明真实来源。无来源的空泛归因删掉。
7. 替换 additionally、crucial、delve、enhance、foster、landscape、pivotal、showcase、testament、underscore、vibrant 这些套式词。
8. 用直接动词说明对象是什么或拥有什么，英文用 `is` 或 `has`。避免 serves as、stands as、boasts、features 等套式。
9. 把 `not just X, but Y` 式强调改为直接陈述。
10. 按实际数量列观点，避免硬凑三项。
11. 同一对象沿用同一名称。
12. 只有两端位于真实量程或尺度上，才写「从 X 到 Y」。
13. 用句号或逗号拆开插述，省去作停顿的长破折号、短破折号、连字符和替代它们的括号。
14. 冒号只用于引出列表或例子，句子之间用句号或逗号。
15. 避免将每个专名或缩写都加粗。
16. 删掉带冒号且复述同行内容的加粗标签。有新信息的加粗导语可以用句号收结。
17. 英文标题使用 sentence case。
18. 去掉装饰性 emoji。
19. 用直引号。
20. 去掉聊天机器人套话，如 `I hope this helps!`。
22. 直接回答，省去开场赞同或赞美。
23. 删填充词。例如 `in order to` 改为 `to`。
24. 一篇稿最多留一个弱化词，英文用 may。
25. 删掉空泛结语。需要说明收尾时写具体计划或事实。
26. 将抽象隐喻名词改成实际对象，如 substrate、wedge、vector、nexus、primitive、harness、surface、scaffolding、paradigm、ratchet、north star、flywheel。
27. 写实际机制或数值，删掉原样放到其他项目也成立的通用句。
28. 一句一个意思，拆开需要反复读的句子。
29. 用主动语态，写出行为主体。主体未知或无关时可省。
30. 删副词或改用强动词。有量值时写出数字。
31. 用常用词，如 `use`。
32. 用字面动作替换隐喻、格言、拟人和比喻动词。
33. 句子写完整。英文句保留所需冠词和动词，展开箭头和缩写。

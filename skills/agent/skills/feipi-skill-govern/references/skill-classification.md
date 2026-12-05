# Skill 主题归类

先确定用户要处理的主要对象，再查目标仓库 `skills/registry.yaml` 的已有归类。按对象选择更容易找到它的一级领域。只有主题可以收窄且子目录有导航价值时，才增加一个子领域。横跨子领域或归属尚未明确的 Skill 直接放在一级领域。工作流、验证及角色是运行契约，可在 Skill 内说明。

例如文字精炼可从 `content/writing/` 查找；跨文稿、演示与交付的内容能力可直接放 `content/`。已经登记的领域与实际路径以 registry 为准。

## 源码、索引与安装

- 源码使用 `skills/<领域>/<Skill ID>/` 或 `skills/<领域>/<子领域>/<Skill ID>/`。工作方式命名见 [命名规范](naming-conventions.md)。
- 初始化用 `--domain`，需要子领域时另给 `--subdomain`。分类用小写 kebab-case。
- `skills/registry.yaml` 仅列仓库相对目录路径。固定入口为 `SKILL.md`，名称和 Description 读 frontmatter，分类由目录推导。仓库校验以索引与实际入口一致为前提。
- Feitato 迁移包集中在 `skills/feitato/<Skill ID>/`，命名见 [命名规范](naming-conventions.md)。
- 安装按 Skill ID 平铺。源码改分类时保留已有调用 ID，同步实际路径调用者，检查现有受管链接并验证隔离重装后的保留和迁移行为。

-- 插件的 yarn.lock 使用 Classic 格式，仅构建时准备对应工具。
-- 快捷键清单（每行一个）：
-- 本文件插件未定义快捷键（可用命令 `:MarkdownPreviewToggle` 手动开关预览）。
return {
  "iamcco/markdown-preview.nvim",
  cmd = { "MarkdownPreviewToggle", "MarkdownPreview", "MarkdownPreviewStop" },
  build = "cd app && npm exec --yes --package=yarn@1 -- yarn install --frozen-lockfile",
  init = function()
    vim.g.mkdp_filetypes = { "markdown" }
  end,
  ft = { "markdown" },
}

-- 沿用 Mac 的编辑习惯，远程终端打开文件时无需下载插件。
vim.g.mapleader = " "
vim.g.maplocalleader = " "
local opt = vim.opt
opt.number = true
opt.relativenumber = true
opt.cursorline = true
opt.signcolumn = "yes"
opt.colorcolumn = "128"
opt.scrolloff = 4
opt.sidescrolloff = 4
opt.tabstop = 2
opt.softtabstop = 2
opt.shiftwidth = 2
opt.expandtab = true
opt.shiftround = true
opt.smartindent = true
opt.ignorecase = true
opt.smartcase = true
opt.wrap = false
opt.mouse = ""

local map = vim.keymap.set
map("n", "<C-j>", "4j")
map("n", "<C-k>", "4k")
map("n", "<C-u>", "16k")
map("n", "<C-d>", "16j")
map("i", "<C-h>", "<Esc>I")
map("i", "<C-l>", "<Esc>A")
map("n", "<leader>ww", "<Cmd>setlocal wrap!<CR>")
map("v", "<", "<gv")
map("v", ">", ">gv")

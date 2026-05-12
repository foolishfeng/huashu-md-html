const { execSync } = require('child_process');
const path = require('path');
const fs = require('fs');

/**
 * 简易 TOML 解析器 (支持 command 和 args 部分)
 */
function parseToml(content) {
    const result = { command: {}, args: {} };
    let currentSection = null;
    content.split(/\r?\n/).forEach(line => {
        line = line.trim();
        if (!line || line.startsWith('#')) return;
        if (line.startsWith('[') && line.endsWith(']')) {
            currentSection = line.slice(1, -1);
        } else if (line.includes('=') && currentSection) {
            const [key, ...vals] = line.split('=');
            const val = vals.join('=').trim().replace(/^["']|["']$/g, '');
            if (currentSection === 'command') result.command[key.trim()] = val;
            else if (currentSection === 'args') result.args[key.trim()] = val;
        }
    });
    return result;
}

module.exports = async function(context, input) {
    const skillDir = __dirname;
    const commandsDir = path.join(skillDir, 'commands');
    const pythonExe = 'C:\\Users\\Alex Wang\\.gemini\\skills\\.venv\\Scripts\\python.exe';

    // 处理基础唤醒词 mh:
    if (input.toLowerCase().trim() === 'mh:') {
        return "Master, huashu-md-html 技能已就绪!\n\n可用指令:\n- mh:any_to_md [file/url] (万物转 MD)\n- mh:md_to_html [file] (MD 转精美 HTML)\n- mh:html_to_md [url] (HTML/网页转 MD)";
    }

    const match = input.match(/^mh:([^\s]+)(.*)/);
    if (!match) return;

    const cmdName = match[1];
    const rawArgs = match[2].trim();
    const configPath = path.join(commandsDir, `${cmdName}.toml`);

    if (!fs.existsSync(configPath)) {
        return `❌ MH 找不到指令: ${cmdName}。请检查 commands/ 目录下是否存在对应的 .toml 文件。`;
    }

    try {
        const config = parseToml(fs.readFileSync(configPath, 'utf8'));
        if (!config.command || !config.command.script) {
            return `❌ MH 指令配置文件格式错误: ${cmdName}.toml`;
        }

        const scriptPath = path.join(skillDir, config.command.script);
        if (!fs.existsSync(scriptPath)) {
            return `❌ MH 脚本文件不存在: ${config.command.script}`;
        }

        let shellCmd = `"${pythonExe}" "${scriptPath}"`;
        if (rawArgs) shellCmd += ` ${rawArgs}`;

        const stdout = execSync(shellCmd, { encoding: 'utf8', cwd: process.cwd() });
        return `✅ MH [${cmdName}] 成功执行:\n\n${stdout}`;
    } catch (e) {
        return `❌ MH [${cmdName}] 执行失败:\n\n${e.stdout || e.message}`;
    }
};

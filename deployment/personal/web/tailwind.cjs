const base = require('../../../frontend/tailwind.config.js')
module.exports = {...base, content: [...base.content, './lib/**/*.ts', '../deployment/personal/web/*.tsx']}

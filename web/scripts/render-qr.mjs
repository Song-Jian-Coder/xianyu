/**
 * 把任意文本渲染成二维码 PNG。
 * 用法：node scripts/render-qr.mjs <out.png> <text>
 * 依赖：qrcode（devDependency，前端真实接后端时也会用它在浏览器渲染登录二维码）
 */
import { resolve } from 'node:path'
import QRCode from 'qrcode'

const [outPath, text] = process.argv.slice(2)
if (!outPath || !text) {
  console.error('usage: node scripts/render-qr.mjs <out.png> <text>')
  process.exit(2)
}

await QRCode.toFile(resolve(outPath), text, {
  width: 480,
  margin: 2,
  errorCorrectionLevel: 'M',
})
console.log(resolve(outPath))

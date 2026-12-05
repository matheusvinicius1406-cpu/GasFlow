const https = require('node:https')
const fs = require('node:fs')
const path = require('node:path')
const dir = __dirname
https
  .createServer(
    { key: fs.readFileSync(path.join(dir, 'key.pem')), cert: fs.readFileSync(path.join(dir, 'cert.pem')) },
    (req, res) => {
      if (req.url === '/health') {
        res.writeHead(200, { 'content-type': 'application/json' })
        res.end(JSON.stringify({ status: 'healthy', service: 'tls-test' }))
        return
      }
      res.writeHead(401, { 'content-type': 'application/json' })
      res.end(JSON.stringify({ detail: 'unauthorized' }))
    },
  )
  .listen(9443, '127.0.0.1', () => console.log('tls-test on 9443'))

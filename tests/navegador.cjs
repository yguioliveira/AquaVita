// Testes de navegador com rede/API simuladas, sem modelos, chaves ou chamadas pagas.
const assert = require('node:assert/strict');
const http = require('node:http');
const { readFile } = require('node:fs/promises');
const { resolve } = require('node:path');
const { chromium } = require(process.env.AQUAVITA_PLAYWRIGHT || 'playwright');

async function main() {
  const pagina = await readFile(resolve(__dirname, '../web/index.html'));
  const server = http.createServer((req, res) => {
    if (req.url === '/') res.writeHead(200, {'Content-Type': 'text/html; charset=utf-8'}).end(pagina);
    else res.writeHead(404).end();
  });
  await new Promise(ok => server.listen(0, '127.0.0.1', ok));
  let browser;
  try {
    const base = `http://127.0.0.1:${server.address().port}`;
    browser = await chromium.launch({headless: true, executablePath: process.env.AQUAVITA_CHROMIUM});
    const page = await browser.newPage({viewport: {width: 320, height: 568}});
    const erros = [];
    page.on('pageerror', e => erros.push(e.message));
    await page.route('**/saude', rota => rota.fulfill({json: {cultivo_ligado: true}}));
    const consultas = [];
    await page.route('**/clima', rota => {
      const pedido = rota.request().postDataJSON();
      consultas.push(pedido);
      if (pedido.cidade === 'Campinas') {
        return rota.fulfill({status: 409, json: {ok: false, codigo: 'local_ambiguo', opcoes: [
          {municipio: 'Campinas', uf: 'SP', lat: -22.9, lon: -47.0},
          {municipio: 'Campinas', uf: 'MG', lat: -15.2, lon: -45.6},
          {municipio: 'Inválido', uf: 'SP', lat: 110, lon: 2},
          null,
        ]}});
      }
      if (pedido.cidade === 'Legado') {
        return rota.fulfill({status: 409, json: {ok: false, codigo: 'local_ambiguo',
          opcoes: ['Campinas, SC', 'Campinas, SP', 'm']}});
      }
      if (pedido.cidade === 'Contingência') return rota.fulfill({json: {
        ok: true, local: 'Campinas, SP', lat: -22.9, lon: -47.1, agora: {},
        data_grade: '2026-12-15', alertas: [], desatualizado: true,
        consultado_em: '2026-12-15T09:00:00-03:00', fonte: {nome: 'Visual Crossing Weather'},
        dias: [{data: '2026-12-15', min: 19, max: 26, chuva_mm: null, icone: '🌧️'}],
      }});
      if (pedido.cidade === 'Indisponível') return rota.fulfill({status: 504, body: ''});
      return rota.fulfill({json: {ok: true, local: pedido.nome || pedido.cidade,
        lat: pedido.lat ?? -22.9, lon: pedido.lon ?? -47.0,
        agora: {icone: '☀️', temperatura: 24, descricao: 'céu limpo', umidade: 54},
        dias: [], alertas: []}});
    });
    let uploads = 0;
    await page.route('**/analisar', rota => {
      uploads++;
      if (uploads === 1) return rota.fulfill({status: 502, contentType: 'text/html', body: '<!DOCTYPE HTML><h1>Bad gateway</h1>'});
      if (uploads === 2) return rota.fulfill({status: 200, contentType: 'application/json', body: ''});
      if (uploads === 3) return rota.fulfill({status: 503, json: {erro: 'Capacidade reduzida, tente novamente.',
                                                               codigo: 'capacidade_temporaria'}});
      return rota.fulfill({json: {classe: 'folha_ruim', achou_folha: true, folha_conferida: true, titulo: 'Alteração',
        texto: 'Triagem de teste', dicas: ['Observe as bordas.'], dicas_titulo: 'Como conferir', aviso: 'Triagem',
        analise_id: 'aaaaaaaaaaaaaaaaaaaaaaaa',
        relatorio: '/relatorio/fixture'}});
    });
    let pdfs = 0;
    await page.route('**/relatorio/fixture', rota => {
      pdfs++;
      return pdfs === 1 ? rota.fulfill({status: 200, contentType: 'text/html', body: '<html>Reiniciando</html>'})
        : rota.fulfill({status: 200, contentType: 'application/pdf', body: '%PDF-1.4\n%fixture'});
    });
    let perguntas = 0;
    const payloads = [];
    await page.route('**/perguntar', rota => {
      perguntas++;
      payloads.push(rota.request().postDataJSON());
      return perguntas === 1 ? rota.fulfill({status: 503, body: ''}) : rota.fulfill({json: {
        resposta: '### Resposta técnica\n\n*Fragaria × ananassa* &amp; **cuidados** [[1]]\n\n' +
          '- Lista de teste\n- Segundo item\n\n[Manual](https://example.com/guia) [XSS](javascript:alert) &lt;img src=x onerror=alert(1)&gt;',
        fontes: [{n: 1, titulo: 'Publicação de teste', instituicao: 'Instituição',
          localizador: {tipo: 'secao_html', valor: 'Sintomas'}, trecho: 'Texto de teste',
          link_pdf: 'https://example.com/cartilha.pdf#page=10'}],
      }});
    });
    await page.goto(base);
    await page.click('#nomepula');
    const pesquisar = async cidade => {
      await page.fill('#cep', cidade);
      await page.click('#cepok');
    };
    await pesquisar('Campinas');
    await page.getByRole('button', {name: 'Campinas, MG', exact: true}).waitFor();
    assert.deepEqual(await page.locator('#opcoeslocais button').allTextContents(), ['Campinas, SP', 'Campinas, MG']);
    await page.getByRole('button', {name: 'Campinas, MG', exact: true}).click();
    await page.getByText(/Campinas, MG · céu limpo/).waitFor();
    assert.deepEqual(consultas.at(-1), {lat: -15.2, lon: -45.6, nome: 'Campinas, MG'});
    await page.click('#tabclima');
    await pesquisar('Legado');
    await page.getByRole('button', {name: 'Campinas, SC', exact: true}).click();
    await page.getByText(/Campinas, SC · céu limpo/).waitFor();
    assert.deepEqual(consultas.at(-1), {cidade: 'Campinas, SC'});
    await page.click('#tabclima');
    await pesquisar('Contingência');
    const cache = page.locator('.bubble').filter({hasText: 'condições atuais indisponíveis'});
    await cache.getByText(/Última previsão disponível/).waitFor();
    assert.match(await cache.textContent(), /2026-12-15T09:00:00-03:00/);
    assert.equal(await cache.getByRole('link', {name: 'Weather Data Provided by Visual Crossing'}).count(), 1);
    assert.equal(await cache.locator('.t').count(), 0);
    await page.click('#tabclima');
    await pesquisar('Indisponível');
    await page.locator('#localmsg').getByText(/servidor pode estar reiniciando/).waitFor();
    await page.click('#localpula');

    const foto = {name:'teste.jpg', mimeType:'image/jpeg', buffer: Buffer.from('fixture de transporte')};
    await page.locator('#file').setInputFiles(foto);
    await page.getByText(/servidor pode estar reiniciando/).last().waitFor();
    assert.equal(uploads, 1);
    await page.getByRole('button', {name:'Tentar novamente', exact:true}).click();
    await page.getByRole('button', {name:'Tentar novamente', exact:true}).waitFor();
    assert.equal(uploads, 2);
    await page.getByRole('button', {name:'Tentar novamente', exact:true}).click();
    await page.getByText('Capacidade reduzida, tente novamente.', {exact:false}).waitFor();
    assert.equal(uploads, 3);
    await page.getByRole('button', {name:'Tentar novamente', exact:true}).click();
    const baixar = page.getByRole('button', {name:/Baixar relatório PDF/});
    await baixar.click();
    await page.getByText(/servidor pode estar reiniciando/).last().waitFor();
    const download = page.waitForEvent('download');
    await baixar.click();
    assert.match((await download).suggestedFilename(), /\.pdf$/);

    await page.locator('#q').fill('Como cuidar da folha?');
    await page.locator('#send').click();
    await page.getByRole('button', {name:'Repetir pergunta', exact:true}).waitFor();
    assert.equal(perguntas, 1);
    await page.getByRole('button', {name:'Repetir pergunta', exact:true}).click();
    await page.getByRole('heading', {name:'Resposta técnica'}).waitFor();
    assert.equal(await page.locator('.txt em').textContent(), 'Fragaria × ananassa');
    assert.equal(await page.locator('.txt strong').textContent(), 'cuidados');
    assert.equal(await page.locator('.txt li').count(), 2);
    assert.equal(await page.locator('.txt [href^="javascript:"], .txt img').count(), 0);
    assert.equal(await page.locator('.txt').getByRole('link', {name:'Manual'}).getAttribute('href'), 'https://example.com/guia');
    await page.locator('.cite').click();
    assert.equal(await page.locator('.sheet').getByRole('link', {name:/abrir a página do PDF/}).getAttribute('href'),
      'https://example.com/cartilha.pdf#page=10');
    assert.match(await page.locator('.sheet').textContent(), /Instituição · Sintomas/);
    assert.doesNotMatch(await page.locator('.sheet').textContent(), /\[object Object\]/);
    await page.keyboard.press('Escape');
    assert.equal(await page.locator('.cite').evaluate(el => el === document.activeElement), true);
    const visual = page.getByRole('button', {name:'Conversar sobre a foto'});
    assert.equal(await visual.evaluate(el => getComputedStyle(el).minHeight), '44px');
    await visual.click();
    await page.waitForFunction(() => document.querySelectorAll('.txt em').length === 2);
    assert.equal(payloads.at(-1).analise_id, 'aaaaaaaaaaaaaaaaaaaaaaaa');
    assert.equal(await page.getByText(/Unexpected token|Unexpected end of JSON|Failed to execute/).count(), 0);
    await page.setViewportSize({width: 1366, height: 900});
    await page.locator('.cite').first().click();
    assert.match(await page.locator('.sheet').textContent(), /Instituição · Sintomas/);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
    assert.deepEqual(erros, []);
    console.log('Navegador: localidades, recuperação HTTP, um POST por clique, PDF e navegação até a fonte passaram.');
  } finally {
    if (browser) await browser.close();
    server.close();
  }
}

main().catch(erro => { console.error(erro); process.exitCode = 1; });

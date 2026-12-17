/**
 * 快手批量下载驱动（基于 polydl）
 *
 * 由 GUI 调用，接收单个 JSON 参数：
 *   {"urls": [...], "cookie": "...", "root": "D:\\快手", "number": "0"}
 *
 * 支持：
 *   - 作者主页链接 (/profile/) -> 批量下载该作者作品
 *   - 单个作品链接 (short-video / v.kuaishou.com) -> 下载单个作品
 *
 * 目录规则：作品直接存到 root\作者名\ ，不建子文件夹。
 * 日志输出到 stdout，由 GUI 捕获显示。
 *
 * 注意：快手对「短时间大量请求」会限流，返回 result=2 / "操作太快了"，
 * 网页端表现为「服务器异常，稍后重试」。本脚本会识别限流、自动退避重试，
 * 并在下载之间加间隔，避免误判为 Cookie 失效。
 */
const path = require('path');
const fs = require('fs');
const {
  KuaishouHandler,
  KuaishouDownloader,
  setConfig,
} = require('polydl');

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// 下载每个作品之间的间隔（毫秒），降低触发风控概率
const WORK_DELAY_MS = 700;
// 触发限流后的退避等待（秒）
const RETRY_WAITS = [15, 30, 60];

function sanitize(name) {
  return String(name || '').replace(/[\\/:*?"<>|]/g, '_').trim().slice(0, 60) || '未知作者';
}

function log(msg) {
  process.stdout.write(msg + '\n');
}

function classify(url) {
  if (/\/profile\//i.test(url)) return 'user';
  if (/short-video|\/fw\/photo\/|v\.kuaishou\.com|chenzhongtech/i.test(url)) return 'detail';
  return 'unknown';
}

function extOf(url, fallback) {
  try {
    const m = String(url || '').split('?')[0].match(/\.[a-zA-Z0-9]+$/);
    return m ? m[0] : fallback;
  } catch (e) { return fallback; }
}

// 生成作品文件名前缀：{create_time}_{work_id}
function fileBase(w) {
  const ct = sanitize(w && w.createTime ? String(w.createTime) : '');
  const id = sanitize(w && w.workId ? String(w.workId) : 'video');
  return (ct ? ct + '_' : '') + id;
}

// 直接探测服务端返回值，拿到真实的 error_msg（polydl 抛出的错误会把真实原因吞掉）
async function probeReason(handler, url) {
  try {
    const uid = await handler.resolveUserId(url);
    const data = await handler.rest.call(
      'POST', '/rest/v/profile/feed',
      { user_id: uid, pcursor: '', page: 'profile' },
      { referer: 'https://www.kuaishou.com/profile/' + uid, extraHeaders: { profile_referer: '' } }
    );
    return { result: data && data.result, msg: (data && (data.error_msg || data.message)) || '' };
  } catch (e) {
    return { result: 0, msg: (e && e.message) ? e.message : String(e) };
  }
}

function isRateLimited(reason, thrownMsg) {
  const m = String((reason && reason.msg) || '') + ' ' + String(thrownMsg || '');
  return (reason && (reason.result === 2 || reason.result === 50)) ||
    /操作太快|稍后|频繁|服务器异常|captcha|risk|400002|too fast/i.test(m);
}

function isLoginExpired(reason, thrownMsg) {
  const m = String((reason && reason.msg) || '') + ' ' + String(thrownMsg || '');
  return (reason && reason.result === 109) || /no login|未登录/i.test(m);
}

async function downloadWorks(works, rootPath, number) {
  const limited = number > 0 ? works.slice(0, number) : works;
  if (limited.length === 0) return { ok: 0, fail: 0, dir: '' };

  // 作者名取第一个作品的作者
  const nickname = sanitize(
    (limited[0] && limited[0].author && limited[0].author.nickname) || ''
  );
  const authorDir = path.join(rootPath, nickname);
  fs.mkdirSync(authorDir, { recursive: true });
  log('作者：' + nickname);
  log('保存目录：' + authorDir);

  // 只复用下载器的底层下载能力（带 Cookie 请求头、断点跳过、重试），
  // 自己指定 filePath，避免 downloadWork 为每个作品建子文件夹。
  const downloader = new KuaishouDownloader({
    downloadPath: authorDir,
    naming: '{create_time}_{work_id}',
    folderize: false,
    cover: false,
    desc: false,
    mediaType: 'all',
    maxConcurrency: 2,
  });

  let ok = 0;
  let fail = 0;
  for (let i = 0; i < limited.length; i++) {
    const w = limited[i];
    const base = fileBase(w);
    log('[' + (i + 1) + '/' + limited.length + '] 下载: ' + base);
    const tasks = [];

    if (w.workType === 'video') {
      // 优先用 bestManifestUrl（按码率/分辨率评分选出的最高画质档），
      // videoUrl 兜底（它可能是较低的默认直链 photoUrl）。
      const best = w.bestManifestUrl || w.videoUrl || '';
      if (best) {
        tasks.push({
          workId: w.workId,
          url: best,
          filePath: path.join(authorDir, base + extOf(best, '.mp4')),
          kind: 'video',
        });
      }
    } else if (w.workType === 'image' && Array.isArray(w.imageUrls)) {
      w.imageUrls.forEach((url, idx) => {
        if (url) tasks.push({
          workId: w.workId,
          url,
          filePath: path.join(authorDir, base + '_' + (idx + 1) + extOf(url, '.jpg')),
          kind: 'image',
          index: idx,
        });
      });
    }

    if (tasks.length === 0) {
      fail++;
      log('  失败：作品无可用媒体地址');
      continue;
    }

    let allOk = true;
    for (const t of tasks) {
      try {
        const r = await downloader.downloadFile(t);
        if (!r.success) {
          allOk = false;
          log('  失败: ' + (r.error || '下载失败'));
        } else if (r.skipped) {
          log('  已存在，跳过: ' + path.basename(t.filePath));
        } else {
          log('  完成: ' + path.basename(t.filePath));
        }
      } catch (e) {
        allOk = false;
        log('  失败: ' + (e && e.message ? e.message : String(e)));
      }
    }
    if (allOk) ok++; else fail++;
    // 轻微限速：避免短时间请求过多再次触发快手风控
    if (WORK_DELAY_MS > 0 && i < limited.length - 1) await sleep(WORK_DELAY_MS);
  }
  return { ok, fail, dir: authorDir };
}

// 获取作者作品列表；遇到限流自动退避重试，并给出准确原因
async function fetchUserWorksWithRetry(handler, url, number) {
  let lastThrown = '';
  for (let attempt = 0; attempt <= RETRY_WAITS.length; attempt++) {
    if (attempt > 0) {
      const wait = RETRY_WAITS[attempt - 1];
      log('  快手限流中，等待 ' + wait + ' 秒后重试（第 ' + attempt + ' 次）...');
      await sleep(wait * 1000);
    }

    const works = [];
    try {
      for await (const page of handler.fetchUserWorks(url, { maxCounts: number })) {
        works.push(...page);
        if (number > 0 && works.length >= number) break;
      }
    } catch (e) {
      lastThrown = (e && e.message) ? e.message : String(e);
      const reason = await probeReason(handler, url);
      log('  获取失败：' + lastThrown);
      if (isRateLimited(reason, lastThrown)) {
        log('  原因：快手限流（服务端返回 ' + JSON.stringify(reason) + '）。');
        log('  说明：这不是脚本故障，也不是 Cookie 失效，通常无需重新扫码。');
        continue;
      }
      if (isLoginExpired(reason, lastThrown)) {
        log('  原因：登录态失效，请在 GUI 里点【扫码登录】重新获取 Cookie。');
      } else {
        log('  原因：服务端返回 ' + JSON.stringify(reason));
      }
      return { works: [], fatal: true };
    }

    if (works.length > 0) {
      log('  获取到 ' + works.length + ' 个作品');
      return { works, fatal: false };
    }

    // 拉到 0 个作品：探测真实原因，若限流则继续退避重试
    const reason = await probeReason(handler, url);
    log('  未获取到作品；服务端返回：' + JSON.stringify(reason));
    if (isRateLimited(reason, lastThrown)) {
      log('  判定为快手限流，稍后自动重试。');
      continue;
    }
    if (isLoginExpired(reason, lastThrown)) {
      log('  判定为登录态失效，请在 GUI 里点【扫码登录】重新获取 Cookie。');
    }
    return { works: [], fatal: true };
  }

  log('  已多次重试仍被快手限流。建议等待 10~30 分钟后再点下载，或换个时间段重试；已下载的文件会自动跳过。');
  return { works: [], fatal: true };
}

async function main() {
  let payload;
  try {
    payload = JSON.parse(process.argv[2]);
  } catch (e) {
    log('错误：参数格式不正确。');
    process.exit(1);
  }

  const urls = (payload.urls || []).map(u => String(u).trim()).filter(Boolean);
  const cookie = String(payload.cookie || '');
  // 仅 Windows 需要把正斜杠转成反斜杠；Linux/macOS 保留原样，否则会把 /home/x 破坏成 \home\x
  let rootPath = String(payload.root || '').replace(/[\\/]+/g, '/');
  if (process.platform === 'win32') rootPath = rootPath.replace(/\//g, '\\');
  const number = parseInt(payload.number, 10) || 0; // 0 = 全部

  if (urls.length === 0) {
    log('错误：没有提供链接。');
    process.exit(1);
  }
  if (!cookie) {
    log('错误：缺少 Cookie。请先在 GUI 的“登录设置”里粘贴快手 Cookie。');
    process.exit(1);
  }
  if (!/kwfv1/.test(cookie) || !/kuaishou\.server\.web/.test(cookie)) {
    log('错误：Cookie 不完整。需要包含 kwfv1 和 kuaishou.server.web*_st。');
    log('请在浏览器登录 kuaishou.com 后，从 F12 -> Network -> 任意请求的请求头复制整段 Cookie。');
    process.exit(1);
  }
  if (!rootPath) {
    log('错误：没有下载路径。');
    process.exit(1);
  }

  setConfig({ cookie });
  const handler = new KuaishouHandler({ cookie });

  log('任务开始：共 ' + urls.length + ' 个链接');
  let totalOk = 0;
  let totalFail = 0;
  let totalSkip = 0;

  for (let ui = 0; ui < urls.length; ui++) {
    const url = urls[ui];
    const kind = classify(url);
    log('[' + (ui + 1) + '/' + urls.length + '] ' +
        (kind === 'user' ? '作者主页' : kind === 'detail' ? '作品链接' : '未知链接') + '：' + url);

    if (kind === 'unknown') {
      log('  跳过：无法识别的链接。');
      totalSkip++;
      continue;
    }

    let works = [];
    if (kind === 'user') {
      log('  正在获取作者作品列表...');
      const r = await fetchUserWorksWithRetry(handler, url, number);
      works = r.works;
    } else {
      try {
        const w = await handler.fetchOneVideo(url);
        if (w) works.push(w);
      } catch (e) {
        log('  获取失败：' + (e && e.message ? e.message : String(e)));
      }
    }

    if (works.length === 0) {
      if (kind !== 'user') log('  未获取到作品，请检查链接和 Cookie。');
      totalFail++;
      continue;
    }

    try {
      const r = await downloadWorks(works, rootPath, number);
      totalOk += r.ok;
      totalFail += r.fail;
    } catch (e) {
      log('  下载失败：' + (e && e.message ? e.message : String(e)));
      totalFail++;
    }
  }

  log('任务结束：成功 ' + totalOk + '，失败 ' + totalFail + '，跳过 ' + totalSkip);
}

main().catch((e) => {
  log('发生错误：' + (e && e.stack ? e.stack : String(e)));
  process.exit(1);
});

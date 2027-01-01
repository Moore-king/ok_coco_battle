"""队伍工坊: 从工坊仓库读索引、下载队伍 zip。只联网和解析, 不碰界面, 后台线程和打本任务都能直接用。

工坊索引有三个源(格式都是 ok-ww char-code CI 生成的 teams.json):
    wk321425/coco-ww-char-code    主源, 随 PR 持续更新
    derek3411888/ok-ww-char-code  社区快照, 有少量主源没有的旧轴
    yamadafz/ok-ww-char-code      社区快照, 有主源没有的队伍/配队
三个源并发拉取后做并集合并(同名代码主源优先), 和 ok-team-workshop-GB 工坊页看到的一致。
每个源/下载地址都展开成 原始 GitHub + ghfast/gh-proxy 加速 + jsDelivr 并发抢答, 谁先成功用谁;
结果写入本地缓存(12 小时), 全部失败时退回过期缓存。
下载只认索引条目的 rawUrl/downloadUrl(或主源 codes/<文件名> 兜底), 校验域名白名单后并发抢答,
索引里旧服务器(okwwcharcode.ok-script.com)/已下线仓库(ok-oldking)的地址会自动映射到社区快照仓库。
原来写在「角色代码」页(src/gui/CharacterCodeTab.py)里, 自动打本也要用, 挪到这里; 那边按原名字导入。
"""
import hashlib
import json
import re
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlparse
from urllib.request import Request

from ok import Logger
from coco_src.char.CustomCharLoader import get_english_char_name, inspect_team_archive, normalize_team
from coco_src.net_ssl import open_url

WORKSHOP_REPO = "wk321425/coco-ww-char-code"
WORKSHOP_BRANCH = "main"
# 三个索引源(顺序有意义: 第 0 个是主源, 同名代码/队伍以主源为准)
WORKSHOP_INDEX_URLS = (
    f"https://raw.githubusercontent.com/{WORKSHOP_REPO}/{WORKSHOP_BRANCH}/teams.json",
    "https://raw.githubusercontent.com/derek3411888/ok-ww-char-code/main/teams.json",
    "https://raw.githubusercontent.com/yamadafz/ok-ww-char-code/main/teams.json",
)
WORKSHOP_TEAM_URLS = tuple(url.replace("/teams.json", "/teams/{slug}.json") for url in WORKSHOP_INDEX_URLS)
# 兼容旧常量: 主源的几个入口
WORKSHOP_BASE_URLS = (
    f"https://raw.githubusercontent.com/{WORKSHOP_REPO}/{WORKSHOP_BRANCH}/",
    f"https://cdn.jsdelivr.net/gh/{WORKSHOP_REPO}@{WORKSHOP_BRANCH}/",
    f"https://fastly.jsdelivr.net/gh/{WORKSHOP_REPO}@{WORKSHOP_BRANCH}/",
)
WORKSHOP_TIMEOUT = 8
WORKSHOP_INDEX_BYTES = 5_000_000
WORKSHOP_USER_AGENT = "ok-wuthering-waves"
# 空串 = 原始 GitHub; 其余是国内可用的加速前缀(与 ok-team-workshop-GB 的 WorkshopNet 一致)
MIRROR_PREFIXES = ("", "https://ghfast.top/", "https://gh-proxy.com/")
ALLOWED_HOSTS = {
    "cfokwwchar.ok-script.com", "raw.githubusercontent.com",
    "ghfast.top", "gh-proxy.com", "cdn.jsdelivr.net",
}
# 索引里 rawUrl 可能指向已下线的 ok-oldking 仓库, 下载时按这些仓库换变体(主源在前)
LIVE_REPOS = (
    "wk321425/coco-ww-char-code",
    "derek3411888/ok-ww-char-code",
    "yamadafz/ok-ww-char-code",
)
# 网络缓存(相对工作目录, 和 cache/endgame 同一个 cache 根); 改缓存结构时加版本号
WORKSHOP_CACHE_DIR = Path("cache") / "char" / "workshop_net"
WORKSHOP_CACHE_VERSION = 1
WORKSHOP_CACHE_TTL = 12 * 3600
FALLBACK_TTL = 180
MERGED_CACHE_KEY = "merged-teams-v1"
logger = Logger.get_logger(__name__)


def _tr(message):
    """界面语言的译文(ok 的翻译表里有这几句报错); 程序没起来(单测)时原样返回。"""
    from ok import og
    if og.app:
        translated = og.app.tr(message)
        if translated:
            return translated
    return message


def workshop_team_slug(team):
    names = sorted((
        re.sub(r"[^A-Za-z0-9-]+", "_", get_english_char_name(name)).strip("_")
        for name in normalize_team(team)
    ), key=str.casefold)
    return "_".join(names)


def workshop_team_urls(team):
    """一支队伍的 teams/<slug>.json 在各源的地址(主源在前)。"""
    slug = quote(workshop_team_slug(team), safe="_-")
    return tuple(url.format(slug=slug) for url in WORKSHOP_TEAM_URLS)


# ---------------------------------------------------------------- 镜像展开 / 校验

def _jsdelivr(url):
    """raw.githubusercontent.com/u/r/branch/path -> cdn.jsdelivr.net/gh/u/r@branch/path"""
    marker = "raw.githubusercontent.com/"
    if marker not in url:
        return None
    parts = url.split(marker, 1)[1].split("/", 3)
    if len(parts) < 4:
        return None
    user, repo, branch, path = parts
    return "https://cdn.jsdelivr.net/gh/%s/%s@%s/%s" % (user, repo, branch, path)


def expand(urls):
    """一个源展开成多条候选(原始 + 加速前缀 + jsDelivr), 去重保序。"""
    out = []
    for url in urls:
        url = str(url or "").strip()
        if not url:
            continue
        for prefix in MIRROR_PREFIXES:
            candidate = (prefix + url) if prefix else url
            if candidate not in out:
                out.append(candidate)
        alt = _jsdelivr(url)
        if alt and alt not in out:
            out.append(alt)
    return out


def repo_variants(url):
    """raw.githubusercontent.com/<user>/<repo>/<branch>/<path> 换仓库, 保留 branch/path。"""
    marker = "raw.githubusercontent.com/"
    if marker not in str(url or ""):
        return []
    parts = str(url).split(marker, 1)[1].split("/", 3)
    if len(parts) < 4:
        return []
    _user, _repo, branch, path = parts
    return ["https://raw.githubusercontent.com/%s/%s/%s" % (repo, branch, path) for repo in LIVE_REPOS]


def is_allowed(url):
    parsed = urlparse(str(url or ""))
    return parsed.scheme == "https" and parsed.hostname in ALLOWED_HOSTS


def _origin_index(url, urls):
    """判断候选 URL 属于第几个原始源(0 = 主源)。"""
    text = str(url)
    for index, source in enumerate(urls):
        source = str(source)
        if text == source or (source and source in text):
            return index
        stripped = source.replace("https://raw.githubusercontent.com/", "")
        if stripped and stripped in text:
            return index
    return len(urls)


def _richness(data):
    """用"队伍数 + 配队条目数"衡量内容完整度, 用来在多个兜底结果里挑最好的。"""
    if not isinstance(data, dict):
        return 0
    teams = data.get("teams")
    if isinstance(teams, list):
        total = len(teams)
        for team in teams:
            if isinstance(team, dict) and isinstance(team.get("codes"), list):
                total += len(team["codes"])
        return total
    codes = data.get("codes")
    return len(codes) if isinstance(codes, list) else 0


def _timestamp(code):
    try:
        return int(code.get("timestamp") or 0)
    except (TypeError, ValueError):
        return 0


# ---------------------------------------------------------------- 缓存

def _cache_path(key):
    digest = hashlib.sha1(("v%d|%s" % (WORKSHOP_CACHE_VERSION, key)).encode("utf-8")).hexdigest()
    return WORKSHOP_CACHE_DIR / (digest + ".json")


def _cache_read(key, allow_stale=False):
    try:
        doc = json.loads(_cache_path(key).read_text("utf-8"))
    except Exception:
        return None
    if not isinstance(doc, dict) or "data" not in doc:
        return None
    age = time.time() - float(doc.get("ts") or 0)
    ttl = float(doc.get("ttl") or WORKSHOP_CACHE_TTL)
    if allow_stale or age <= ttl:
        return doc["data"]
    return None


def _cache_write(key, data, ttl=None):
    try:
        path = _cache_path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps({"ts": time.time(), "ttl": int(ttl or WORKSHOP_CACHE_TTL), "data": data},
                                  ensure_ascii=False), "utf-8")
        tmp.replace(path)
    except Exception:
        pass


def _request(url, limit, timeout):
    request = Request(url, headers={"User-Agent": WORKSHOP_USER_AGENT})
    with open_url(request, timeout=timeout) as response:
        content = response.read(limit + 1)
    if len(content) > limit:
        raise ValueError("response too large")
    return content


class _WorkshopDownloadError(ValueError):
    def __init__(self, message, failures):
        super().__init__(message)
        self.failures = list(failures)


# ---------------------------------------------------------------- JSON 抓取

def fetch_json(urls, limit, timeout=6.0, budget=12.0, primary_wait=10.0, use_cache=True):
    """抓 JSON: 主源优先(主源任意镜像成功就采用), 主源全失败才退备源; 镜像并发抢答, 命中缓存毫秒级返回。"""
    urls = [str(url) for url in urls]
    canonical = urls[0] if urls else ""
    if use_cache and canonical:
        cached = _cache_read(canonical)
        if cached is not None:
            return cached

    candidates = []
    for url in urls:
        for candidate in expand([url]):
            if candidate not in candidates:
                candidates.append(candidate)
    if not candidates:
        raise ValueError(_tr("Workshop data source is unavailable."))

    failures = []
    best_fallback = None
    too_large = False
    started = time.monotonic()
    pool = ThreadPoolExecutor(max_workers=min(8, len(candidates)), thread_name_prefix="workshop-json")
    futures = {pool.submit(_request, url, limit, timeout): url for url in candidates}
    try:
        for future in as_completed(futures, timeout=budget):
            url = futures[future]
            origin = _origin_index(url, urls)
            try:
                content = future.result()
            except HTTPError as error:
                failures.append("%s: HTTP %s" % (url, error.code))
                continue
            except (URLError, OSError, ValueError) as error:
                if "response too large" in str(error):
                    too_large = True
                failures.append("%s: %s" % (url, error))
                continue
            except Exception as error:  # noqa: BLE001 单个镜像的意外错误不影响其它镜像
                failures.append("%s: %s" % (url, error))
                continue
            try:
                data = json.loads(content.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                failures.append("%s: invalid JSON" % url)
                continue
            if origin == 0:
                if canonical:
                    _cache_write(canonical, data)
                return data
            if best_fallback is None or _richness(data) > _richness(best_fallback):
                best_fallback = data
            if time.monotonic() - started >= primary_wait:
                break
    except TimeoutError:
        failures.append("race timeout")
    finally:
        pool.shutdown(wait=False, cancel_futures=True)

    if best_fallback is not None:
        if canonical:
            _cache_write(canonical, best_fallback, ttl=FALLBACK_TTL)
        return best_fallback
    if canonical:
        stale = _cache_read(canonical, allow_stale=True)
        if stale is not None:
            return stale
    if too_large:
        raise ValueError(_tr("Workshop response is too large."))
    detail = "; ".join(failures[:3]) or "no mirror responded"
    raise ValueError(f"工坊连不上({detail})。GitHub 和加速镜像都试过了, 检查网络或开代理后再试。")


# ---------------------------------------------------------------- 兼容旧接口: 从主源取单个文件

def fetch_workshop_file(path, max_bytes):
    """从工坊主源仓库取一个文件(path 相对仓库根), 几个入口挨个试; 仓库里没有这个文件返回 None。

    索引读取走三源并集(fetch_all_workshop_teams), 这里保留给旧调用/单个文件。"""
    last_error = None
    quoted = quote(path, safe="/_-.")
    for index, base in enumerate(WORKSHOP_BASE_URLS):
        url = base + quoted
        logger.info(f"char code workshop request: {url}")
        try:
            with open_url(Request(url, headers={"User-Agent": WORKSHOP_USER_AGENT}),
                          timeout=WORKSHOP_TIMEOUT) as response:
                content = response.read(max_bytes + 1)
        except HTTPError as error:
            # 只有 GitHub 自己说 404 才算仓库里没这个文件; 备用入口的 404 多半是它回源失败
            if error.code == 404 and index == 0:
                return None
            logger.warning(f"char code workshop {base} failed: {error}")
            last_error = error
            continue
        except OSError as error:
            # 连不上、超时、证书问题: 换下一个入口
            logger.warning(f"char code workshop {base} failed: {error}")
            last_error = error
            continue
        if len(content) > max_bytes:
            raise ValueError(_tr("Workshop response is too large."))
        return content
    raise ValueError(f"工坊连不上({last_error})。GitHub 和 jsDelivr 都试过了, 检查网络或开代理后再试。")


def parse_workshop_index(payload):
    """teams.json 的内容 -> 一条条代码(每条带上 team / members), 新的在前。"""
    if not isinstance(payload, dict) or not isinstance(payload.get("teams"), list):
        raise ValueError(_tr("Workshop response is invalid."))
    all_codes = []
    for team_entry in payload["teams"]:
        if not isinstance(team_entry, dict):
            continue
        team_str = team_entry.get("team", "")
        members = team_entry.get("members", [])
        codes = team_entry.get("codes", [])
        for code in codes:
            if not isinstance(code, dict):
                continue
            item = dict(code)
            if "team" not in item or not item["team"]:
                item["team"] = team_str
            if "members" not in item or not item["members"]:
                item["members"] = members
            all_codes.append(item)

    return sorted(all_codes, key=_timestamp, reverse=True)


def fetch_all_workshop_teams(force=False):
    """三个源并发拉取 teams.json 并做并集合并; 同名代码主源优先; 结果缓存(force=True 强制联网刷新)。

    某个源失败不影响其余源(该源自己的网络缓存过期也会退回上次结果); 三个源全失败才报错(先退过期合并缓存)。"""
    if not force:
        cached = _cache_read(MERGED_CACHE_KEY)
        if isinstance(cached, list):
            return [code for code in cached if isinstance(code, dict)]

    def fetch_one(index_url):
        payload = fetch_json((index_url,), 5_000_000, timeout=6.0, budget=12.0, primary_wait=8.0,
                             use_cache=not force)
        teams = payload.get("teams") if isinstance(payload, dict) else None
        return index_url, (teams if isinstance(teams, list) else [])

    merged_codes = {}
    merged_members = {}
    failures = []
    got_any = False
    pool = ThreadPoolExecutor(max_workers=len(WORKSHOP_INDEX_URLS), thread_name_prefix="workshop-idx")
    futures = {pool.submit(fetch_one, url): url for url in WORKSHOP_INDEX_URLS}
    try:
        for future in as_completed(futures, timeout=30):
            index_url = futures[future]
            try:
                index_url, teams = future.result()
            except Exception as error:  # noqa: BLE001 单源失败不影响其余源
                logger.warning(f"char code workshop index failed: {index_url}: {error}")
                failures.append(f"{index_url}: {error}")
                continue
            got_any = True
            for team_entry in teams:
                if not isinstance(team_entry, dict):
                    continue
                slug = team_entry.get("slug") or team_entry.get("team", "")
                team_str = team_entry.get("team", "")
                members = team_entry.get("members", [])
                if slug and slug not in merged_members:
                    merged_members[slug] = members or team_str
                for code in team_entry.get("codes", []):
                    if not isinstance(code, dict):
                        continue
                    item = dict(code)
                    if not item.get("team"):
                        item["team"] = team_str
                    if not item.get("members"):
                        item["members"] = merged_members.get(slug, members)
                    key = (slug, item.get("filename") or item.get("rawUrl") or item.get("downloadUrl"))
                    # 同名代码多源都在时优先主源(持续更新、URL 最可能有效)
                    if key not in merged_codes or index_url == WORKSHOP_INDEX_URLS[0]:
                        merged_codes[key] = item
    except TimeoutError:
        failures.append("index timeout")
    finally:
        pool.shutdown(wait=False, cancel_futures=True)

    if not got_any:
        stale = _cache_read(MERGED_CACHE_KEY, allow_stale=True)
        if isinstance(stale, list) and stale:
            return [code for code in stale if isinstance(code, dict)]
        detail = "; ".join(failures[:3]) or "no source responded"
        raise ValueError(f"工坊连不上({detail})。三个工坊源和加速镜像都试过了, 检查网络或开代理后再试。")

    all_codes = list(merged_codes.values())
    all_codes.sort(key=_timestamp, reverse=True)
    # 有源失败时只短缓存, 免得残缺并集留 12 小时
    _cache_write(MERGED_CACHE_KEY, all_codes, ttl=None if not failures else FALLBACK_TTL)
    return all_codes


def fetch_workshop_index():
    """拉一次整份工坊索引(三源并发并集, 强制联网) -> (一条条代码, 内容是几点的)。

    上游 v4.0.18 起 axis_catalog.update_workshop_codes 用这个: taken 记作缓存文件的修改时间,
    之后拿到的索引比缓存旧就不盖掉。本插件三源并集本身就取最新, taken 按拉到的当时算。"""
    return fetch_all_workshop_teams(force=True), time.time()


def fetch_workshop_codes(team):
    expected_members = sorted((get_english_char_name(name) for name in normalize_team(team)), key=str.casefold)
    payload = fetch_json(workshop_team_urls(team), 2_000_000, primary_wait=0.0)
    if not isinstance(payload, dict) or not isinstance(payload.get("codes"), list):
        raise ValueError(_tr("Workshop response is invalid."))
    members = payload.get("members")
    if members is not None and sorted(members, key=str.casefold) != expected_members:
        raise ValueError(_tr("Workshop returned a different team."))
    codes = [code for code in payload["codes"] if isinstance(code, dict)]
    return sorted(codes, key=_timestamp, reverse=True)


def workshop_code_members(code):
    """工坊索引里一条代码的队伍成员(英文显示名, 小写排序), 用来和本地队伍对上号。"""
    members = code.get("members")
    if not isinstance(members, list) or not members:
        members = str(code.get("team") or "").split(",")
    return sorted(str(member).strip().casefold() for member in members if str(member).strip())


def team_workshop_members(team):
    return sorted(get_english_char_name(name).casefold() for name in normalize_team(team))


# ---------------------------------------------------------------- 下载 ZIP

def _normalize_download_url(url):
    """旧服务器(okwwcharcode.ok-script.com)已下线: 文件实际在社区快照仓库 codes/ 下,
    归到 raw.githubusercontent.com 主源路径, 后面 repo_variants 会按三源仓库换路径再并发试。"""
    url = str(url or "").strip()
    if not url:
        return ""
    parsed = urlparse(url)
    if parsed.hostname == "okwwcharcode.ok-script.com":
        parsed = parsed._replace(scheme="https", netloc="raw.githubusercontent.com",
                                 path=f"/{WORKSHOP_REPO}/{WORKSHOP_BRANCH}{parsed.path}")
        return parsed.geturl()
    return url


def workshop_archive_urls(code):
    """索引条目的下载地址候选(校验过的 rawUrl / downloadUrl + 主源 codes/<文件名> 兜底)。"""
    filename = Path(str(code.get("filename") or "")).name
    if not filename.lower().endswith(".zip"):
        raise ValueError(_tr("Workshop download URL is invalid."))
    urls = []
    for key in ("rawUrl", "downloadUrl"):
        url = _normalize_download_url(code.get(key))
        if url and is_allowed(url) and url not in urls:
            urls.append(url)
    legacy = f"https://raw.githubusercontent.com/{WORKSHOP_REPO}/{WORKSHOP_BRANCH}/codes/{quote(filename)}"
    if legacy not in urls:
        urls.append(legacy)
    return filename, urls


def fetch_bytes(urls, limit, timeout=12.0, budget=16.0):
    """下载字节: 校验域名白名单 -> 展开仓库变体与镜像 -> 并发抢答, 返回第一个成功的字节串。"""
    for url in urls:
        if not is_allowed(url):
            raise ValueError(_tr("Workshop download URL is invalid."))
    bases = []
    for url in urls:
        if url not in bases:
            bases.append(url)
        for variant in repo_variants(url):
            if variant not in bases:
                bases.append(variant)
    candidates = expand(bases)
    failures = []
    pool = ThreadPoolExecutor(max_workers=min(8, len(candidates)), thread_name_prefix="workshop-bytes")
    futures = {pool.submit(_request, url, limit, timeout): url for url in candidates}
    try:
        for future in as_completed(futures, timeout=budget):
            url = futures[future]
            try:
                return future.result()
            except HTTPError as error:
                failures.append("%s: HTTP %s" % (url, error.code))
            except Exception as error:  # noqa: BLE001 单个镜像失败换其余
                failures.append("%s: %s" % (url, error))
    except TimeoutError:
        failures.append("race timeout")
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    raise _WorkshopDownloadError("workshop download failed: %s" % "; ".join(failures[:4]), failures)


def download_workshop_archive(code):
    """下载索引里一条代码的 zip 并拆开校验, 返回 inspect_team_archive 的结果。只做联网和解析, 可以放后台线程。

    地址只用索引条目的 rawUrl/downloadUrl(旧服务器/已下线仓库会自动映射到社区快照仓库)和主源 codes/<文件名> 兜底,
    都先过域名白名单; 每个地址展开镜像与仓库变体并发抢答。"""
    filename, urls = workshop_archive_urls(code)
    try:
        content = fetch_bytes(urls, 20_000_000)
    except _WorkshopDownloadError as error:
        if error.failures and all("HTTP 404" in item for item in error.failures):
            raise ValueError(f"工坊里找不到 {filename}, 可能刚被删掉或改名, 关掉工坊重新打开再试。") from None
        raise ValueError(f"工坊下载失败({filename}): {'; '.join(error.failures[:2])}。检查网络或开代理后再试。") from None
    with tempfile.TemporaryDirectory() as temp_dir:
        archive_path = Path(temp_dir) / filename
        archive_path.write_bytes(content)
        return inspect_team_archive(archive_path)

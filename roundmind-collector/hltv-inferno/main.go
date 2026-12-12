// RoundMind · Inferno Demo archives (HLTV 4–5 stars).
//
// Build in this directory (Go 1.26 or later). For a standalone copy without a
// module, first run "go mod init roundmind/hltv-inferno" and
// "go get golang.org/x/net/html@v0.65.0".
// Linux:   go build -o RoundMind-Inferno main.go
// Windows: go build -o RoundMind-Inferno.exe main.go
//
// Use only under written permission for the authorized network and scope.
// First run discovers results unless matches.json is already present.
// --list previews the local selection offline. --refresh refreshes results.
// Optional config.json example:
// {"whitelist":["Vitality","MOUZ"],"blacklist":["G2"],"min_stars":4,
//
//	"since":"2024-01-01","max_downloads":3,"interval_seconds":12,"refresh":false}
//
// Either team can qualify. The blacklist always wins. Requests are sequential.
// Use one instance per folder. Ctrl+C to stop. Restart to skip completed files.
// Only the original series archives are saved to downloads/. No extraction,
// browser sessions, replay ingestion or changes to RoundMind databases.
package main

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"golang.org/x/net/html"
	"io"
	"log"
	"net/http"
	"net/url"
	"os"
	"os/signal"
	"path/filepath"
	"regexp"
	"runtime"
	"slices"
	"strconv"
	"strings"
	"time"
)

type Match struct {
	ID, URL, Day, TeamA, TeamB, Event, Score, Format, Demo string
	Stars                                                  int
}

type Config struct {
	Whitelist []string `json:"whitelist"`
	Blacklist []string `json:"blacklist"`
	MinStars  int      `json:"min_stars"`
	Since     string   `json:"since"`
	Interval  int      `json:"interval_seconds"`
	Max       int      `json:"max_downloads"`
	Refresh   bool     `json:"refresh"`
}

func defaults() Config {
	return Config{Whitelist: []string{}, Blacklist: []string{}, MinStars: 4, Interval: 12}
}

func config(path string) (Config, error) {
	c := defaults()
	b, err := os.ReadFile(path)
	if errors.Is(err, os.ErrNotExist) {
		return c, save(path, c)
	}
	if err != nil {
		return c, err
	}
	d := json.NewDecoder(bytes.NewReader(bytes.TrimPrefix(b, []byte{0xef, 0xbb, 0xbf})))
	d.DisallowUnknownFields()
	if err := d.Decode(&c); err != nil {
		return c, err
	}
	if d.Decode(new(any)) != io.EOF || c.MinStars < 4 || c.MinStars > 5 || c.Interval < 5 || c.Interval > 86400 || c.Max < 0 {
		return c, errors.New("请核对 config.json：星级 4 或 5，请求间隔 5–86400 秒，下载上限为非负整数")
	}
	if c.Since != "" {
		if _, err = time.Parse(time.DateOnly, c.Since); err != nil {
			return c, err
		}
	}
	return c, nil
}

func teamKey(s string) string {
	s = strings.ToLower(strings.Join(strings.Fields(s), " "))
	switch s {
	case "navi", "na'vi", "na’vi":
		return "natus vincere"
	case "nip":
		return "ninjas in pyjamas"
	case "vp":
		return "virtus.pro"
	case "faze clan":
		return "faze"
	case "the mongolz", "mongolz":
		return "the mongolz"
	case "team liquid":
		return "liquid"
	case "team vitality":
		return "vitality"
	case "mousesports":
		return "mouz"
	}
	return s
}

func (c Config) allows(m Match) bool {
	a, b := teamKey(m.TeamA), teamKey(m.TeamB)
	hit := func(names []string) bool {
		for _, name := range names {
			k := teamKey(name)
			if k == a || k == b {
				return true
			}
		}
		return false
	}
	return m.Stars >= 4 && m.Stars <= 5 && m.Stars >= c.MinStars && m.Day >= c.Since && !hit(c.Blacklist) && (len(c.Whitelist) == 0 || hit(c.Whitelist))
}

func save(path string, data any) error {
	f, err := os.CreateTemp(filepath.Dir(path), ".roundmind-*.json.tmp")
	if err != nil {
		return err
	}
	defer os.Remove(f.Name())
	enc := json.NewEncoder(f)
	enc.SetIndent("", "  ")
	err = enc.Encode(data)
	if err == nil {
		err = f.Sync()
	}
	closeErr := f.Close()
	if err != nil {
		return err
	}
	if closeErr != nil {
		return closeErr
	}
	return os.Rename(f.Name(), path)
}

// Pace page loads and downloads on the same clock. No automatic retries.
type runner struct {
	ctx    context.Context
	cfg    Config
	last   time.Time
	root   string
	report *log.Logger
}

func (r *runner) wait() error {
	next := r.last.Add(time.Duration(r.cfg.Interval) * time.Second)
	if delay := time.Until(next); delay > 0 {
		timer := time.NewTimer(delay)
		defer timer.Stop()
		select {
		case <-r.ctx.Done():
			return r.ctx.Err()
		case <-timer.C:
		}
	}
	r.last = time.Now()
	return r.ctx.Err()
}

func (r *runner) page(address string) (io.Reader, error) {
	if err := r.wait(); err != nil {
		return nil, err
	}
	client := &http.Client{Timeout: 50 * time.Second, CheckRedirect: func(_ *http.Request, _ []*http.Request) error { return http.ErrUseLastResponse }}
	req, err := http.NewRequestWithContext(r.ctx, http.MethodGet, address, nil)
	if err != nil {
		return nil, err
	}
	req.Header.Set("User-Agent", "RoundMind-Demo/1.0")
	resp, err := client.Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	if resp.StatusCode == 404 || resp.StatusCode == 410 {
		return nil, os.ErrNotExist
	}
	if resp.StatusCode != 200 || resp.Header.Get("Cf-Mitigated") != "" {
		return nil, fmt.Errorf("HLTV HTTP %d，已暂停，请核对授权网络及网站提示", resp.StatusCode)
	}
	const limit = 12 << 20
	b, err := io.ReadAll(io.LimitReader(resp.Body, limit+1))
	if err != nil {
		return nil, err
	}
	if len(b) > limit {
		return nil, errors.New("比赛页超出大小限制")
	}
	return bytes.NewReader(b), nil
}

func (r *runner) refresh(previous []Match) ([]Match, error) {
	demos := map[string]string{}
	for _, m := range previous {
		demos[m.ID] = m.Demo
	}
	seen := map[string]bool{}
	var all []Match
	link := resultOrigin + "/results?map=de_inferno&stars=4"
	offset := 0
	for link != "" {
		r.report.Printf("获取 HLTV 赛果，起始位置 %d", offset)
		body, err := r.page(link)
		if err != nil {
			return nil, err
		}
		page, next, err := parseResults(body)
		if err != nil {
			return nil, err
		}
		for _, m := range page {
			if !seen[m.ID] {
				m.Demo = demos[m.ID]
				all = append(all, m)
				seen[m.ID] = true
			}
		}
		if next == "" {
			break
		}
		u, err := url.Parse(next)
		if err != nil {
			return nil, err
		}
		n, err := strconv.Atoi(u.Query().Get("offset"))
		if err != nil {
			return nil, err
		}
		if n <= offset {
			break
		}
		if n != offset+100 || n > 100000 {
			return nil, errors.New("分页位置异常，保留旧清单")
		}
		offset, link = n, next
	}
	return all, nil
}

func validate(ms []Match) error {
	seen := map[string]bool{}
	for _, m := range ms {
		p := resultPath.FindStringSubmatch(m.URL)
		_, err := time.Parse(time.DateOnly, m.Day)
		if p == nil || p[2] != m.ID || m.URL != resultOrigin+p[1] || err != nil || seen[m.ID] ||
			m.TeamA == "" || m.TeamB == "" || m.Stars < 4 || m.Stars > 5 || (m.Demo != "" && !archiveSource.MatchString(m.Demo)) {
			return fmt.Errorf("比赛清单记录异常：%s", m.ID)
		}
		seen[m.ID] = true
	}
	return nil
}

func (r *runner) run(list bool) error {
	path := filepath.Join(r.root, "matches.json")
	dest := filepath.Join(r.root, "downloads")
	var ms []Match
	b, err := os.ReadFile(path)
	if err == nil {
		if err = json.Unmarshal(b, &ms); err != nil {
			return err
		}
		if err = validate(ms); err != nil {
			return err
		}
	} else if !errors.Is(err, os.ErrNotExist) {
		return err
	}
	if !list && (r.cfg.Refresh || len(ms) == 0) {
		ms, err = r.refresh(ms)
		if err != nil {
			return err
		}
		if err = validate(ms); err != nil {
			return err
		}
		if err = save(path, ms); err != nil {
			return err
		}
	}
	var todo []int
	for i, m := range ms {
		if r.cfg.allows(m) {
			todo = append(todo, i)
			if list {
				fmt.Printf("%s\t%d\t%s\t%s vs %s\t%s\n", m.Day, m.Stars, m.ID, m.TeamA, m.TeamB, m.Event)
			}
		}
	}
	if list {
		return nil
	}
	r.report.Printf("RoundMind · Inferno | %d 场，筛选后 %d 场 | 录像保存到 %s", len(ms), len(todo), dest)
	if err = os.MkdirAll(dest, 0755); err != nil {
		return err
	}
	done, skipped, missing := 0, 0, 0
	for j, i := range todo {
		if r.ctx.Err() != nil {
			return r.ctx.Err()
		}
		if r.cfg.Max > 0 && done >= r.cfg.Max {
			break
		}
		m := &ms[i]
		r.report.Printf("[%d/%d] %s %d星 %s vs %s  #%s", j+1, len(todo), m.Day, m.Stars, m.TeamA, m.TeamB, m.ID)
		if m.Demo == "" {
			body, e := r.page(m.URL)
			if errors.Is(e, os.ErrNotExist) {
				r.report.Print("比赛页已下线，跳过")
				missing++
				continue
			}
			if e != nil {
				return e
			}
			m.Demo, e = parseMatch(body)
			if e != nil {
				return e
			}
			if m.Demo == "" {
				r.report.Print("暂无可核对的 Inferno 录像，跳过")
				missing++
				continue
			}
			if err = save(path, ms); err != nil {
				return err
			}
		}
		prefix := "Inferno-" + m.ID + "-" + archiveSource.FindStringSubmatch(m.Demo)[1] + "-"
		name, e := existingArchive(dest, prefix)
		if e != nil {
			return e
		}
		if name != "" {
			skipped++
			r.report.Print("文件已校验，跳过")
			continue
		}
		if err = r.wait(); err != nil {
			return err
		}
		r.report.Print("正在获取整场 Demo 压缩包…")
		name, e = fetchArchive(r.ctx, m.Demo, dest, m.ID)
		if errors.Is(e, os.ErrNotExist) {
			missing++
			r.report.Print("下载链接已下线，跳过")
			continue
		}
		if e != nil {
			return fmt.Errorf("比赛 #%s：%w", m.ID, e)
		}
		done++
		r.report.Printf("已保存 %s", name)
	}
	r.report.Printf("完成 · 新增 %d 个，已有 %d 个，无可用录像 %d 场", done, skipped, missing)
	return nil
}

func start() error {
	exe, err := os.Executable()
	if err != nil {
		return err
	}
	root := flag.String("dir", filepath.Dir(exe), "存放配置、比赛清单及 downloads 的目录")
	list := flag.Bool("list", false, "只查看本地筛选结果，不联网")
	refresh := flag.Bool("refresh", false, "重新获取 HLTV 赛果并下载")
	flag.Parse()
	if flag.NArg() != 0 {
		return errors.New("不支持的位置参数，请查看 --help")
	}
	if err = os.MkdirAll(*root, 0755); err != nil {
		return err
	}
	var w io.Writer = os.Stdout
	if !*list {
		f, err := os.OpenFile(filepath.Join(*root, "RoundMind.log"), os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0644)
		if err != nil {
			return err
		}
		defer f.Close()
		w = io.MultiWriter(os.Stdout, f)
	}
	report := log.New(w, "", log.LstdFlags)
	c, err := config(filepath.Join(*root, "config.json"))
	if err == nil {
		c.Refresh = c.Refresh || *refresh
		ctx, cancel := signal.NotifyContext(context.Background(), os.Interrupt)
		defer cancel()
		r := runner{ctx: ctx, cfg: c, root: *root, report: report}
		err = r.run(*list)
	}
	if err != nil {
		report.Printf("暂停：%v", err)
	}
	return err
}
func main() {
	if err := start(); err != nil {
		fmt.Fprintln(os.Stderr, err)
		if runtime.GOOS == "windows" {
			time.Sleep(8 * time.Second)
		}
		os.Exit(1)
	}
}

const resultOrigin = "https://www.hltv.org"

var (
	resultPath = regexp.MustCompile(`^(?:https://(?:www\.)?hltv\.org)?(/matches/([1-9][0-9]{0,17})/[a-zA-Z0-9_.-]+)$`)
	demoPath   = regexp.MustCompile(`^(?:https://(?:www\.)?hltv\.org)?(/download/demo/[1-9][0-9]{0,17})$`)
)

func attr(n *html.Node, key string) string {
	for _, a := range n.Attr {
		if a.Key == key {
			return a.Val
		}
	}
	return ""
}

func elements(n *html.Node, selector string) (found []*html.Node) {
	for e := range n.Descendants() {
		if e.Type != html.ElementNode {
			continue
		}
		if e.Data == selector || (selector[0] == '.' && slices.Contains(strings.Fields(attr(e, "class")), selector[1:])) {
			found = append(found, e)
		}
	}
	return
}

func nodeText(n *html.Node) string {
	var s strings.Builder
	for c := range n.Descendants() {
		if c.Type == html.TextNode {
			s.WriteString(c.Data)
		}
	}
	return strings.Join(strings.Fields(s.String()), " ")
}

func firstText(n *html.Node, class string) string {
	if a := elements(n, class); len(a) > 0 {
		return nodeText(a[0])
	}
	return ""
}

// Rebuild pagination links from the validated offset; never forward arbitrary query parameters.
func resultsPage(doc *html.Node) string {
	maxOffset := 0
	for _, a := range elements(doc, "a") {
		u, err := url.Parse(attr(a, "href"))
		if err != nil || u.Path != "/results" || u.User != nil || u.Opaque != "" {
			continue
		}
		if (u.Scheme != "" || u.Host != "") && (u.Scheme != "https" || (u.Host != "www.hltv.org" && u.Host != "hltv.org")) {
			continue
		}
		q := u.Query()
		offset, err := strconv.Atoi(q.Get("offset"))
		if err == nil && q.Get("map") == "de_inferno" && q.Get("stars") == "4" && offset > maxOffset {
			maxOffset = offset
		}
	}
	if maxOffset == 0 {
		return ""
	}
	return resultOrigin + "/results?offset=" + strconv.Itoa(maxOffset) + "&stars=4&map=de_inferno"
}

func parseResults(r io.Reader) ([]Match, string, error) {
	doc, err := html.Parse(r)
	if err != nil {
		return nil, "", err
	}
	var matches []Match
	seen := make(map[string]bool)
	for _, list := range elements(doc, ".results-sublist") {
		for _, row := range elements(list, ".result-con") {
			// Featured cards are outside the filter and have no grouping timestamp.
			stamp := attr(row, "data-zonedgrouping-entry-unix")
			if stamp == "" {
				continue
			}
			ms, err := strconv.ParseInt(stamp, 10, 64)
			teams := elements(row, ".team")
			links := elements(row, "a")
			stars := elements(row, ".stars")
			if err != nil || len(stamp) != 13 || len(teams) != 2 || len(links) == 0 || len(stars) != 1 {
				return nil, "", errors.New("HLTV 赛果字段异常，已停止")
			}
			path := resultPath.FindStringSubmatch(attr(links[0], "href"))
			if path == nil {
				return nil, "", errors.New("HLTV 比赛链接异常，已停止")
			}
			count := len(elements(stars[0], ".fa-star"))
			if count < 4 || count > 5 || seen[path[2]] {
				continue
			}
			m := Match{ID: path[2], URL: resultOrigin + path[1], Day: time.UnixMilli(ms).UTC().Format("2006-01-02"),
				TeamA: nodeText(teams[0]), TeamB: nodeText(teams[1]), Stars: count,
				Event: firstText(row, ".event-name"), Score: firstText(row, ".result-score"), Format: firstText(row, ".map-text")}
			if m.TeamA == "" || m.TeamB == "" {
				return nil, "", errors.New("HLTV 缺少战队名称，已停止")
			}
			seen[m.ID] = true
			matches = append(matches, m)
		}
	}
	if len(matches) == 0 {
		return nil, "", errors.New("未找到四星及以上赛果，可能需要验证或页面已改变")
	}
	return matches, resultsPage(doc), nil
}

func parseMatch(r io.Reader) (string, error) {
	doc, err := html.Parse(r)
	if err != nil {
		return "", err
	}
	maps := elements(doc, ".mapholder")
	if len(maps) == 0 {
		return "", errors.New("未找到比赛地图，可能需要验证或页面已改变")
	}
	for _, game := range maps {
		name := firstText(game, ".mapname")
		inferno := strings.EqualFold(name, "Inferno")
		for _, img := range elements(game, ".minimap") {
			if img.Data == "img" && attr(img, "src") == "/img/static/maps/inferno.png" {
				inferno = true
			}
		}
		if !inferno {
			if name == "" {
				return "", errors.New("HLTV 地图名称缺失，已停止")
			}
			continue
		}
		scores := elements(game, ".results-team-score")
		if len(scores) != 2 {
			return "", errors.New("HLTV 地图比分字段异常，已停止")
		}
		a, b := nodeText(scores[0]), nodeText(scores[1])
		if a == "-" || b == "-" {
			continue
		}
		left, e1 := strconv.ParseUint(a, 10, 16)
		right, e2 := strconv.ParseUint(b, 10, 16)
		if e1 != nil || e2 != nil {
			return "", errors.New("HLTV 地图比分无法识别，已停止")
		}
		if left == 0 && right == 0 {
			continue
		}
		for _, link := range elements(doc, "a") {
			if path := demoPath.FindStringSubmatch(attr(link, "href")); path != nil {
				return resultOrigin + path[1], nil
			}
		}
	}
	return "", nil
}

var archiveSource = regexp.MustCompile(`^https://(?:www\.)?hltv\.org(?::443)?/download/demo/([1-9][0-9]{0,17})$`)
var archiveMatch = regexp.MustCompile(`^[1-9][0-9]{0,17}$`)
var archiveHost = regexp.MustCompile(`^([a-z0-9-]+\.)*(hltv\.org|hltv\.pro|hltvcdn\.com)(:443)?$`)

const archiveMin = 1024
const archiveMax = 6 << 30

func archiveRedirect(u *url.URL) bool {
	return u.Scheme == "https" && u.User == nil && u.Opaque == "" && archiveHost.MatchString(strings.ToLower(u.Host))
}

func archiveType(head [8]byte) string {
	switch {
	case string(head[:7]) == "Rar!\x1a\x07\x00", string(head[:]) == "Rar!\x1a\x07\x01\x00":
		return ".rar"
	case string(head[:6]) == "7z\xbc\xaf\x27\x1c":
		return ".7z"
	case string(head[:4]) == "PK\x03\x04":
		return ".zip"
	}
	return ""
}

// The digest in the name lets subsequent runs verify the file offline without a sidecar.
func existingArchive(dir, prefix string) (string, error) {
	entries, err := os.ReadDir(dir)
	if err != nil {
		return "", fmt.Errorf("读取下载目录失败：%w", err)
	}
	for _, e := range entries {
		name := e.Name()
		if !strings.HasPrefix(name, prefix) || !e.Type().IsRegular() {
			continue
		}
		f, err := os.Open(filepath.Join(dir, name))
		if err != nil {
			return "", fmt.Errorf("无法读取已有文件：%w", err)
		}
		hash := sha256.New()
		var head [8]byte
		_, err = io.ReadFull(f, head[:])
		n, readErr := io.Copy(hash, io.LimitReader(io.MultiReader(bytes.NewReader(head[:]), f), archiveMax+1))
		f.Close()
		ext := archiveType(head)
		if err != nil || readErr != nil || n < archiveMin || n > archiveMax || ext == "" || name != fmt.Sprintf("%s%x%s", prefix, hash.Sum(nil), ext) {
			return "", fmt.Errorf("已有文件校验不通过，请手动检查：%s", name)
		}
		return name, nil
	}
	return "", nil
}

// fetchArchive handles one explicitly selected official download. No background retries.
func fetchArchive(ctx context.Context, rawURL, destDir, matchID string) (string, error) {
	m := archiveSource.FindStringSubmatch(rawURL)
	if m == nil || !archiveMatch.MatchString(matchID) {
		return "", errors.New("请输入正式的 HLTV Demo 下载链接和数字比赛编号")
	}
	if err := os.MkdirAll(destDir, 0755); err != nil {
		return "", fmt.Errorf("创建下载目录失败：%w", err)
	}
	prefix := "Inferno-" + matchID + "-" + m[1] + "-"
	if name, err := existingArchive(destDir, prefix); err != nil || name != "" {
		return name, err
	}

	client := &http.Client{Timeout: 2 * time.Hour, CheckRedirect: func(r *http.Request, via []*http.Request) error {
		if len(via) > 4 || !archiveRedirect(r.URL) {
			return http.ErrUseLastResponse
		}
		return nil
	}}
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, rawURL, nil)
	if err != nil {
		return "", errors.New("无法创建请求")
	}
	req.Header.Set("Accept-Encoding", "identity")
	req.Header.Set("User-Agent", "RoundMind-Demo/1.0")
	resp, err := client.Do(req)
	if err != nil {
		return "", errors.New("连接失败、请求取消或超时，已停止")
	}
	defer resp.Body.Close()
	if resp.StatusCode == 404 || resp.StatusCode == 410 {
		return "", os.ErrNotExist
	}
	if resp.StatusCode != http.StatusOK {
		return "", fmt.Errorf("HTTP %d，访问受限、链接失效或跳转未获允许，已停止", resp.StatusCode)
	}
	if strings.Contains(strings.ToLower(resp.Header.Get("Content-Type")), "html") {
		return "", errors.New("收到网页或验证页，已停止")
	}
	if resp.ContentLength > archiveMax || (resp.ContentLength >= 0 && resp.ContentLength < archiveMin) {
		return "", errors.New("压缩包长度异常或超过 6 GiB")
	}
	var head [8]byte
	if _, err = io.ReadFull(resp.Body, head[:]); err != nil {
		return "", errors.New("文件头不完整")
	}
	ext := archiveType(head)
	if ext == "" {
		return "", errors.New("仅接受 RAR、7z 或 ZIP 文件，已停止")
	}

	tmp, err := os.CreateTemp(destDir, ".roundmind-*.part")
	if err != nil {
		return "", fmt.Errorf("创建临时文件失败：%w", err)
	}
	defer os.Remove(tmp.Name())
	hash := sha256.New()
	n, copyErr := io.Copy(io.MultiWriter(tmp, hash), io.LimitReader(io.MultiReader(bytes.NewReader(head[:]), resp.Body), archiveMax+1))
	closeErr := tmp.Close()
	if copyErr != nil || closeErr != nil || n < archiveMin || n > archiveMax || (resp.ContentLength >= 0 && n != resp.ContentLength) {
		return "", errors.New("下载中断、长度异常或磁盘写入失败，文件未保存")
	}
	name := fmt.Sprintf("%s%x%s", prefix, hash.Sum(nil), ext)
	// Hard-link the closed file atomically without replacing an existing file.
	if err = os.Link(tmp.Name(), filepath.Join(destDir, name)); err != nil {
		return "", fmt.Errorf("保存失败，请检查重名文件及磁盘是否支持硬链接：%w", err)
	}
	return name, nil
}

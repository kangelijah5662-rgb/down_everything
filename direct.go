// Local extension for VideoSave. Upstream res-downloader v4's original
// FileDownloader is used without starting Wails, the proxy or a plugin.
package main

import (
	"context"
	"encoding/json"
	"fmt"
	"github.com/rs/zerolog"
	"io"
	"net/url"
	"os"
	"path/filepath"
	"res-downloader/internal/config"
	"res-downloader/internal/download"
	"res-downloader/internal/logging"
	"strings"
	"time"
)

func videoSaveDirect() int {
	if len(os.Args) != 2 {
		return 2
	}
	var input struct {
		URL  string
		Path string
	}
	if json.NewDecoder(io.LimitReader(os.Stdin, 65536)).Decode(&input) != nil {
		return 2
	}
	u, err := url.Parse(input.URL)
	if err != nil || u.User != nil || u.Hostname() == "" || (u.Scheme != "https" && u.Scheme != "http") {
		return 2
	}
	// Only create a new file in an app-generated private staging directory.
	if !filepath.IsAbs(input.Path) || !strings.HasPrefix(filepath.Base(filepath.Dir(input.Path)), ".partial-") {
		return 2
	}
	if _, err := os.Lstat(input.Path); !os.IsNotExist(err) {
		return 2
	}
	logger := &logging.Logger{Logger: zerolog.Nop()}
	root, err := os.UserHomeDir()
	if err != nil {
		return 1
	}
	dir := filepath.Join(root, "Library", "Preferences", "res-downloader")
	cfg := &config.Config{UseHeaders: "default", UserAgent: "VideoSave/2.0 res-downloader", TaskNumber: 4}
	if _, e := os.Stat(filepath.Join(dir, "config.json")); e == nil {
		c := config.New(dir, logger, "zh").Snapshot()
		cfg.TaskNumber = max(2, min(8, c.TaskNumber))
	}
	ctx, cancel := context.WithTimeout(context.Background(), 59*time.Minute)
	defer cancel()
	fd := download.NewFileDownloaderContext(ctx, input.URL, input.Path, "", cfg.TaskNumber, nil, cfg, logger)
	if err := fd.Start(); err != nil {
		if strings.Contains(err.Error(), "403") || strings.Contains(err.Error(), "401") {
			return 4
		}
		return 1
	}
	stat, err := os.Stat(fd.FileName)
	if err != nil || !stat.Mode().IsRegular() || stat.Size() == 0 || fd.FileName != input.Path || (fd.TotalSize > 0 && fd.TotalSize != stat.Size()) {
		return 1
	}
	fmt.Println(stat.Size())
	return 0
}

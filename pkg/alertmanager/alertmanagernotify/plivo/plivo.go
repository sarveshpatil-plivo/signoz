// Copyright (c) 2026 SigNoz, Inc.
// Copyright 2019 Prometheus Team
// SPDX-License-Identifier: Apache-2.0

package plivo

import (
	"bytes"
	"context"
	"encoding/json"
	"io"
	"log/slog"
	"net/http"
	"strings"

	"github.com/SigNoz/signoz/pkg/alertmanager/alertmanagertemplate"
	"github.com/SigNoz/signoz/pkg/errors"
	"github.com/SigNoz/signoz/pkg/types/alertmanagertypes"
	commoncfg "github.com/prometheus/common/config"

	"github.com/prometheus/alertmanager/notify"
	"github.com/prometheus/alertmanager/template"
	"github.com/prometheus/alertmanager/types"
)

const (
	Integration    = "plivo"
	defaultAPIHost = "https://api.plivo.com/v1/Account/"
	messageType    = "sms"
	dstSeparator   = "<"
)

type Notifier struct {
	conf      *alertmanagertypes.PlivoReceiverConfig
	tmpl      *template.Template
	logger    *slog.Logger
	client    *http.Client
	retrier   *notify.Retrier
	templater alertmanagertypes.Templater

	postFunc func(ctx context.Context, client *http.Client, url, authID, authToken string, body io.Reader) (*http.Response, error)
}

type request struct {
	Source      string `json:"src"`
	Destination string `json:"dst"`
	Text        string `json:"text"`
	Type        string `json:"type"`
}

func New(c *alertmanagertypes.PlivoReceiverConfig, t *template.Template, l *slog.Logger, templater alertmanagertypes.Templater, httpOpts ...commoncfg.HTTPClientOption) (*Notifier, error) {
	client, err := notify.NewClientWithTracing(*c.HTTPConfig, Integration, httpOpts...)
	if err != nil {
		return nil, err
	}

	return &Notifier{
		conf:      c,
		tmpl:      t,
		logger:    l,
		client:    client,
		retrier:   &notify.Retrier{},
		templater: templater,
		postFunc:  postJSON,
	}, nil
}

func (n *Notifier) Notify(ctx context.Context, as ...*types.Alert) (bool, error) {
	key, err := notify.ExtractGroupKey(ctx)
	if err != nil {
		return false, err
	}
	logger := n.logger.With(slog.Any("group_key", key))
	logger.DebugContext(ctx, "extracted group key")

	message, err := n.prepareMessage(ctx, as)
	if err != nil {
		n.logger.ErrorContext(ctx, "failed to prepare notification content", errors.Attr(err))
		return false, err
	}

	if strings.TrimSpace(n.conf.Source) == "" {
		return false, errors.NewInvalidInputf(errors.CodeInvalidInput, "plivo notifier requires a source number (src)")
	}
	if len(n.conf.Dst) == 0 {
		return false, errors.NewInvalidInputf(errors.CodeInvalidInput, "plivo notifier requires at least one destination number (dst)")
	}

	req := &request{
		Source:      n.conf.Source,
		Destination: strings.Join(n.conf.Dst, dstSeparator),
		Text:        message,
		Type:        messageType,
	}

	var buf bytes.Buffer
	if err := json.NewEncoder(&buf).Encode(req); err != nil {
		return false, err
	}

	resp, err := n.postFunc(ctx, n.client, n.apiURL(), n.conf.AuthID, string(n.conf.AuthToken), &buf) //nolint:bodyclose
	if err != nil {
		if ctx.Err() != nil {
			err = errors.NewInternalf(errors.CodeInternal, "failed to post to plivo: %v", context.Cause(ctx))
		}
		return true, notify.RedactURL(err)
	}
	defer notify.Drain(resp)

	shouldRetry, err := n.retrier.Check(resp.StatusCode, resp.Body)
	if err != nil {
		return shouldRetry, notify.NewErrorWithReason(notify.GetFailureReasonFromStatusCode(resp.StatusCode), err)
	}

	return shouldRetry, nil
}

func (n *Notifier) prepareMessage(ctx context.Context, alerts []*types.Alert) (string, error) {
	customTitle, customBody := alertmanagertemplate.ExtractTemplatesFromAnnotations(alerts)
	result, err := n.templater.Expand(ctx, alertmanagertypes.ExpandRequest{
		TitleTemplate:        customTitle,
		BodyTemplate:         customBody,
		DefaultTitleTemplate: n.conf.Title,
		DefaultBodyTemplate:  n.conf.Text,
	}, alerts)
	if err != nil {
		return "", err
	}

	var builder strings.Builder
	builder.WriteString(result.Title)
	for _, body := range result.Body {
		if body == "" {
			continue
		}
		builder.WriteString("\n")
		builder.WriteString(body)
	}

	return builder.String(), nil
}

func (n *Notifier) apiURL() string {
	if n.conf.APIURL != nil {
		return n.conf.APIURL.String()
	}
	return defaultAPIHost + n.conf.AuthID + "/Message/"
}

func postJSON(ctx context.Context, client *http.Client, url, authID, authToken string, body io.Reader) (*http.Response, error) {
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, url, body)
	if err != nil {
		return nil, err
	}
	req.Header.Set("Content-Type", "application/json")
	req.SetBasicAuth(authID, authToken)
	return client.Do(req)
}

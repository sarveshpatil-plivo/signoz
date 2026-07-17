package alertmanagertypes

import (
	"github.com/prometheus/alertmanager/config"
	commoncfg "github.com/prometheus/common/config"
)

type PlivoReceiverConfig struct {
	config.NotifierConfig `yaml:",inline" json:",inline"`

	HTTPConfig *commoncfg.HTTPClientConfig `yaml:"http_config,omitempty" json:"http_config,omitempty"`

	APIURL    *config.URL   `yaml:"api_url,omitempty" json:"api_url,omitempty"`
	AuthID    string        `yaml:"auth_id,omitempty" json:"auth_id,omitempty"`
	AuthToken config.Secret `yaml:"auth_token,omitempty" json:"auth_token,omitempty"`
	Source    string        `yaml:"src,omitempty" json:"src,omitempty"`
	Dst       []string      `yaml:"dst,omitempty" json:"dst,omitempty"`
	Title     string        `yaml:"title,omitempty" json:"title,omitempty"`
	Text      string        `yaml:"text,omitempty" json:"text,omitempty"`
}

var DefaultPlivoReceiverConfig = PlivoReceiverConfig{
	NotifierConfig: config.NotifierConfig{
		VSendResolved: false,
	},
	Title: `[{{ .Status | toUpper }}{{ if eq .Status "firing" }}:{{ .Alerts.Firing | len }}{{ end }}] {{ .CommonLabels.alertname }}`,
	Text: `{{ range .Alerts -}}
Alert: {{ .Labels.alertname }}{{ if .Labels.severity }} ({{ .Labels.severity }}){{ end }}{{ if .Annotations.summary }}
Summary: {{ .Annotations.summary }}{{ end }}{{ if .Annotations.description }}
Description: {{ .Annotations.description }}{{ end }}
{{ end }}`,
}

func (c *PlivoReceiverConfig) UnmarshalYAML(unmarshal func(any) error) error {
	*c = DefaultPlivoReceiverConfig
	type plain PlivoReceiverConfig
	return unmarshal((*plain)(c))
}

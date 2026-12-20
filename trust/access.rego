package aitrust

import rego.v1

default allow := false

# Example tenant restriction with read-only tools disabled.
allow if {
    input.tenant == "demo"
    input.action in {"ask", "start", "status", "approve", "reject"}
}

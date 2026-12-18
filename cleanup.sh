#!/usr/bin/env bash
helm uninstall notes || true
helm uninstall cnpg -n cnpg-system || true
k3d cluster delete hw

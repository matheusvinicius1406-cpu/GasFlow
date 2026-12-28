import React from "react";
import { fireEvent, render } from "@testing-library/react-native";

import ProofScreen from "../../src/screens/ProofScreen";
import UpdateScreen from "../../src/screens/UpdateScreen";
import type { AppUpdateState, UseAppUpdate } from "../../src/updater/useAppUpdate";

const mockUseAppUpdate = jest.fn<UseAppUpdate, []>();
jest.mock("../../src/updater/useAppUpdate", () => ({
  useAppUpdate: () => mockUseAppUpdate(),
}));

describe("ProofScreen — acessibilidade", () => {
  const baseProps: React.ComponentProps<typeof ProofScreen> = {
    deliveryId: "d1",
    deliveryStatus: "ARRIVED",
    photoCount: 0,
    signatureCount: 0,
    uploading: false,
    error: null,
    success: null,
    onUpload: jest.fn(async () => undefined),
    onClose: jest.fn(),
  };

  it("área de assinatura tem rótulo e dica para leitor de tela", () => {
    const { getByLabelText } = render(<ProofScreen {...baseProps} />);
    const pad = getByLabelText("Área de assinatura do cliente");
    expect(pad.props.accessibilityHint).toMatch(/assinar com o dedo/i);
  });

  it("ações desabilitadas expõem estado disabled e rótulo", () => {
    const { getByLabelText } = render(<ProofScreen {...baseProps} />);
    expect(getByLabelText("Enviar assinatura").props.accessibilityState).toMatchObject({
      disabled: true,
    });
    expect(getByLabelText("Enviar foto").props.accessibilityState).toMatchObject({
      disabled: true,
    });
    expect(getByLabelText("Tirar foto").props.accessibilityRole).toBe("button");
  });

  it("build sem módulo nativo mostra aviso e bloqueia a captura", () => {
    const { getByText, getByLabelText } = render(<ProofScreen {...baseProps} />);
    expect(getByText(/captura de comprovante não está disponível neste build/i)).toBeTruthy();
    expect(getByLabelText("Tirar foto").props.accessibilityState).toMatchObject({ disabled: true });
  });
});

describe("UpdateScreen — acessibilidade", () => {
  function updateHook(state: Partial<AppUpdateState>): UseAppUpdate {
    return {
      state: {
        phase: "downloading",
        manifest: {
          schema_version: 1,
          application_id: "com.gasflow.driver",
          channel: "stable",
          version_name: "1.2.6",
          version_code: 9,
          minimum_supported_version_code: 1,
          runtime_version: "1.2.6",
          apk_url: "https://example.test/app.apk",
          apk_sha256: "abc",
          apk_size_bytes: 1024,
          release_date: "2026-12-16",
          changelog: ["Correções"],
          mandatory: false,
        },
        required: false,
        progress: 0.4,
        bytesWritten: 400,
        bytesTotal: 1000,
        error: null,
        currentVersion: "1.2.5",
        sizeLabel: "1 KB",
        lastCheckedAt: null,
        ...state,
      },
      checkNow: jest.fn(async () => undefined),
      start: jest.fn(async () => undefined),
      cancel: jest.fn(async () => undefined),
      retry: jest.fn(async () => undefined),
      dismiss: jest.fn(async () => undefined),
      openSettings: jest.fn(async () => undefined),
      resumeInstall: jest.fn(async () => undefined),
    };
  }

  it("título é cabeçalho e barra de download é progressbar com valor", () => {
    mockUseAppUpdate.mockReturnValue(updateHook({}));
    const { getByRole, getByLabelText } = render(<UpdateScreen />);

    expect(getByRole("header").props.children).toBe("Atualização disponível");

    const bar = getByLabelText("Progresso do download da atualização");
    expect(bar.props.accessibilityRole).toBe("progressbar");
    expect(bar.props.accessibilityValue).toMatchObject({ min: 0, max: 100, now: 40, text: "40%" });
  });
});

import React from "react";
import { fireEvent, render } from "@testing-library/react-native";

import DeliveryDetailScreen from "../../src/screens/DeliveryDetailScreen";

function setup(overrides: Partial<React.ComponentProps<typeof DeliveryDetailScreen>> = {}) {
  const props: React.ComponentProps<typeof DeliveryDetailScreen> = {
    delivery: {
      delivery_id: "d1",
      customer_name: "Maria",
      address: "Rua A, 10",
      phone: "(11) 99999-0000",
      status: "EN_ROUTE",
      latitude: -23.5,
      longitude: -46.6,
    },
    onStart: jest.fn(),
    onArrive: jest.fn(),
    onComplete: jest.fn(),
    onFail: jest.fn(),
    ...overrides,
  };
  return { props, ...render(<DeliveryDetailScreen {...props} />) };
}

describe("DeliveryDetailScreen — acessibilidade", () => {
  it("linha do tempo expõe o estado de cada etapa por texto", () => {
    const { getByLabelText } = setup();
    expect(getByLabelText("Entrega atribuída: concluída")).toBeTruthy();
    expect(getByLabelText("A caminho do cliente: etapa atual")).toBeTruthy();
    expect(getByLabelText("Chegou ao endereço: pendente")).toBeTruthy();
    expect(getByLabelText("Entrega confirmada: pendente")).toBeTruthy();
  });

  it("entrega pendente deixou todas as etapas como pendentes", () => {
    const { getByLabelText, getByText } = setup({
      delivery: {
        delivery_id: "d2",
        customer_name: "João",
        address: "Rua B, 20",
        phone: "",
        status: "PENDING",
      },
    });
    expect(getByLabelText("Entrega atribuída: pendente")).toBeTruthy();
    expect(getByLabelText("A caminho do cliente: pendente")).toBeTruthy();
    expect(getByText(/Aguardando atribuição pela operação/)).toBeTruthy();
  });

  it("selo de sincronização tem rótulo acessível e estado no resultado", () => {
    const { getByLabelText, getByText } = setup({
      delivery: {
        delivery_id: "d3",
        customer_name: "Ana",
        address: "Rua C, 30",
        phone: "",
        status: "DELIVERED",
      },
      pendingSync: true,
    });
    expect(getByLabelText("Aguardando sincronização com o servidor")).toBeTruthy();
    expect(getByText(/Salva neste aparelho e aguardando envio ao servidor/)).toBeTruthy();
  });

  it("falha pendente de sincronização não diz que o servidor registrou", () => {
    const { getByText } = setup({
      delivery: {
        delivery_id: "d4",
        customer_name: "Carlos",
        address: "Rua D, 40",
        phone: "",
        status: "FAILED",
      },
      pendingSync: true,
    });
    expect(getByText(/O motivo foi salvo neste aparelho e aguarda envio ao servidor/)).toBeTruthy();
  });

  it("botão Reportar problema anuncia estado expanded ao abrir os motivos", () => {
    const { getByLabelText, getByTestId, queryByTestId } = setup();
    const toggle = getByLabelText("Reportar problema com a entrega");
    expect(toggle.props.accessibilityRole).toBe("button");
    expect(toggle.props.accessibilityState).toMatchObject({ expanded: false, disabled: false });

    fireEvent.press(toggle);

    expect(getByLabelText("Reportar problema com a entrega").props.accessibilityState).toMatchObject({
      expanded: true,
    });
    expect(getByTestId("delivery-fail-reasons")).toBeTruthy();
    expect(queryByTestId("delivery-fail-CUSTOMER_ABSENT")).toBeTruthy();
  });

  it("concluir entrega pede confirmação em dois botões rotulados", () => {
    const onComplete = jest.fn();
    const { getByTestId, getByText } = setup({
      delivery: {
        delivery_id: "d5",
        customer_name: "Paula",
        address: "Rua E, 50",
        phone: "",
        status: "ARRIVED",
      },
      onComplete,
    });

    fireEvent.press(getByTestId("delivery-complete"));
    expect(getByText("Confirmar entrega?")).toBeTruthy();

    const confirm = getByTestId("delivery-complete-confirm");
    expect(confirm.props.accessibilityLabel).toBe("Confirmar entrega");
    fireEvent.press(confirm);
    expect(onComplete).toHaveBeenCalled();
  });
});

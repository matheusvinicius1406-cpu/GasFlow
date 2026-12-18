import React from "react";
import { fireEvent, render } from "@testing-library/react-native";

import DeliveriesScreen from "../../src/screens/DeliveriesScreen";
import type { RouteDelivery } from "../../src/screens/RouteTodayScreen";

const DELIVERIES: RouteDelivery[] = [
  { delivery_id: "d1", customer_name: "Maria", address: "Rua A, 10", status: "EN_ROUTE" },
  { delivery_id: "d2", customer_name: "João", address: "Rua B, 20", status: "DELIVERED" },
];

function setup(overrides: Partial<React.ComponentProps<typeof DeliveriesScreen>> = {}) {
  const props: React.ComponentProps<typeof DeliveriesScreen> = {
    deliveries: DELIVERIES,
    onRefresh: jest.fn(),
    onOpenDelivery: jest.fn(),
    connectionMode: "lan",
    ...overrides,
  };
  return render(<DeliveriesScreen {...props} />);
}

describe("DeliveriesScreen — acessibilidade", () => {
  it("chips de filtro têm papel de aba e estado selected", () => {
    const { getByTestId, getAllByRole } = setup();
    const tabs = getAllByRole("tab").filter((node) =>
      String(node.props.testID ?? "").startsWith("deliveries-filter-"),
    );
    expect(tabs.length).toBe(7);

    const all = getByTestId("deliveries-filter-all");
    expect(all.props.accessibilityRole).toBe("tab");
    expect(all.props.accessibilityState).toMatchObject({ selected: true });
    expect(all.props.accessibilityLabel).toBe("Filtrar por Todas, 2 entregas");

    const active = getByTestId("deliveries-filter-active");
    expect(active.props.accessibilityState).toMatchObject({ selected: false });
    expect(active.props.accessibilityLabel).toBe("Filtrar por Em andamento, 1 entrega");
  });

  it("selecionar filtro atualiza o estado selecionado do chip", () => {
    const { getByTestId } = setup();
    fireEvent.press(getByTestId("deliveries-filter-active"));
    expect(getByTestId("deliveries-filter-active").props.accessibilityState).toMatchObject({
      selected: true,
    });
    expect(getByTestId("deliveries-filter-all").props.accessibilityState).toMatchObject({
      selected: false,
    });
  });

  it("campo de busca tem rótulo e botão limpar com rótulo", () => {
    const { getByLabelText, queryByLabelText } = setup();
    const search = getByLabelText("Buscar entregas por cliente, endereço ou número do pedido");
    expect(queryByLabelText("Limpar busca")).toBeNull();

    fireEvent.changeText(search, "maria");
    const clear = getByLabelText("Limpar busca");
    expect(clear.props.accessibilityRole).toBe("button");

    fireEvent.press(clear);
    expect(
      getByLabelText("Buscar entregas por cliente, endereço ou número do pedido").props.value,
    ).toBe("");
  });

  it("card com ação pendente anuncia aguardando sincronização", () => {
    const { getByTestId } = setup({ pendingSyncIds: ["d1"] });
    const chip = getByTestId("delivery-card-d1");
    expect(chip.props.accessibilityLabel).toContain("Aguardando sincronização");
    const cardOk = getByTestId("delivery-card-d2");
    expect(cardOk.props.accessibilityLabel).not.toContain("Aguardando sincronização");
  });
});

package com.commerce.catalog.api;

import java.util.List;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotEmpty;
import jakarta.validation.constraints.Size;

public record BatchUpsertRequest(
		@NotEmpty @Size(max = 500) List<@Valid ProductUpsertRequest> products) {
}

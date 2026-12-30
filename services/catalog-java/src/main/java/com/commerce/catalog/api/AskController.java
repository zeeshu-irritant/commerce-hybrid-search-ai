package com.commerce.catalog.api;

import jakarta.validation.Valid;

import com.commerce.catalog.ask.AskRequest;
import com.commerce.catalog.ask.AskService;
import com.commerce.catalog.ask.PublicAskResponse;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/v1/ask")
public class AskController {

	private final AskService askService;

	public AskController(AskService askService) {
		this.askService = askService;
	}

	@PostMapping
	public ResponseEntity<PublicAskResponse> ask(@Valid @RequestBody AskRequest request) {
		return ResponseEntity.ok(askService.ask(request));
	}
}
